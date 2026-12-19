"""
@header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '小苹果',
  lang: 'hipy'
})
"""
# -*- coding: utf-8 -*-
# 站点: 小苹果（APP 采集源，原配置用壳内置 csp_AppDrama 引擎）
# 原型 ext: {"appName":"小苹果","pkg":"com.juechufsh.android.xpg1",
#            "site":"https://xpgandroid03-1372779881.cos.ap-beijing.myqcloud.com/app_xpg_android.txt",
#            "version":"1.0.0.3","decrypt":"0","publicKey":...,"dataKey":...,"dataIv":...}
# 协议: site 配置下载 -> {"domain":"http://122.228.193.211:18008"} 作为接口域
#       请求头 publicParams = AES-256-CBC(commonKey) 加密的设备信息(hex)
#       签名 sig = RSA(公钥, ts+random+vApp)；业务参数走 protobuf + AES-ECB(dataKey)
#       响应亦为 protobuf（取 field 3）
# 依赖: pycryptodome（Crypto.Cipher.AES / PKCS1_v1_5）；缺失时本源无法工作
# ★ 2026-10-23 用「小苹果影视_v1.0.0.7新.apk」复核结论：
#   1) 协议零改动：APK 内全部 .proto 字段号（ApiResult.data=3 / SecureRequest 1-5 /
#      RSARequest 1-5 / Drama 1,2,3,5,13,14,page.16 / DramaVideo 2,4,9,10 /
#      DramaDetail 2,9,12,25,1,18,26,videos=29 / ParsePlayUrl 1,6-map）与端点
#      （getCategory/getDetail/category/search/videoUsableUrl/zone）与本实现完全吻合。
#   2) ★★ 版本号不能跟着 APK 升到 1.0.0.7：活域名后端 122.228.193.211:18008 对签名里的
#      vApp（version 去点）有校验，vName=1.0.0.7 会让首页/分类返回空，vName=1.0.0.3 正常
#      （A/B 实测：21 条 vs 0 条，交替复测稳定）。必须保持 version=1.0.0.3。
#      原因：v1.0.0.7 客户端走的是另一套分发（APK 里 ossnew.txt 已 404、site_config 加密），
#      当前可用的仍是 1.0.0.3 ext 指向的这套后端。
#   3) 端到端实测(2026-10-23)：init 1.1s / 10 分类 / 7 带筛选 / 首页 90 / 分类 21(pagecount 1672) /
#      详情 8 线路 / 播放 parse=0 直链 m3u8 / 搜索命中。脚本 tvbox/probe/test_xpg.py 可复测。
# ★ 2026-10-24 分类栏检修（getCategory 实返回 10 个 typeId）：
#   4) CCTV(id=21)/地方卫视(id=22) 的 typePid=20，是「直播」的子分类、无独立内容接口，
#      单独按 typeId 查 drama/category 恒返回 ApiResult{200}+空data（点了就空白）→ homeContent
#      按 typePid!=0 过滤掉，分类栏 10→8；其频道走「直播」分类的 class 筛选(CCTV/地方卫视) 即可。
#   5) 4K专区(id=23) 同 drama/category 也恒返回空：站点把 4K 内容放在首页精选区块
#      「4K大片」+「4K好剧」(from=manual) 下发。故 categoryContent 对 tid=23 改从该区块取
#      （实测 20 条、详情 4 线路可播放），按 limit 切片翻页；区块名含「4K」即收录，5 分钟缓存。
#   6) 图片显示修复(2026-10-24)：实测约 14% 封面为 WebP(nos.netease.com 为主 + 若干 bf/pic 图床)，
#      部分 TVBox/电视盒图片渲染器不显示 WebP -> 统一经 wsrv.nl 转 jpg 再下发(_norm_pic 覆盖
#      首页/分类/4K/搜索/详情全部出图点)。非 WebP 原样不动；wsrv 返回 200 image/jpeg 实测可用。
#   7) 封面二次加固(2026-11-10)：抽样 215 条封面实测仍有 32 条裂图，两类根因 ——
#      a) 百度 gimg(gimg0.baidu.com，21 条/9.8%)：站点把 & 做了**双层**转义(&amp;amp;)，
#         原 _norm_pic 只 unescape 一次 -> 残留 &amp; -> 请求恒 400；图本身是好的，深度解码后 200。
#         同批 URL 还带站点自打的 #err fragment，先剥掉再判形态。
#      b) nos.netease.com(11 条)：URL 后缀写 .jpg，服务端实际回 webp，后缀判断失效 ->
#         该域统一经 wsrv 转 jpg（20 条原本 jpeg 的对照全部 200，无副作用）。
#      修复后同口径复测 215/215 全部 200 且落为 jpeg/png，异常归零。
# 本资源仅可用于个人学习爬虫技术，请勿用于商业用途

# -*- coding: utf-8 -*-
import base64
import html
import json
import random
import re
import struct
import sys
import time
import uuid
from urllib.parse import quote

sys.path.append('..')

try:
    import requests
except Exception:
    requests = None

try:
    from Crypto.Cipher import AES, PKCS1_v1_5
    from Crypto.PublicKey import RSA
    from Crypto.Util.Padding import pad, unpad
except Exception:
    AES = PKCS1_v1_5 = RSA = None

# ★2026-12-19 模拟器精简CPython 无 pycryptodome: 纯 Python 兜底(AES 用宿主自带 pyaes, RSA 用内置实现)
#   语义与 pycryptodome 一致(AES ECB/CBC + PKCS#7 pad/unpad + RSA PKCS#1 v1.5 加密)。
if AES is None:
    def pad(data, block_size=16):
        n = block_size - (len(data) % block_size)
        return data + bytes([n]) * n

    def unpad(data, block_size=16):
        if not data:
            raise ValueError("empty data")
        n = data[-1]
        if n < 1 or n > block_size or n > len(data):
            raise ValueError("bad padding")
        if any(b != n for b in data[-n:]):
            raise ValueError("bad padding")
        return data[:-n]

    class _NSRsaKey(object):
        def __init__(self, n, e):
            self.n = n
            self.e = e
            self.size = (n.bit_length() + 7) // 8

    class RSA(object):
        @staticmethod
        def import_key(der):
            buf = der if isinstance(der, (bytes, bytearray)) else bytes(str(der), "utf-8")

            def _tlv(b, pos):
                tag = b[pos]
                pos += 1
                ln = b[pos]
                pos += 1
                if ln & 0x80:
                    cnt = ln & 0x7f
                    ln = int.from_bytes(b[pos:pos + cnt], "big")
                    pos += cnt
                return tag, b[pos:pos + ln], pos + ln

            _, seq, _ = _tlv(buf, 0)
            tag1, v1, p1 = _tlv(seq, 0)
            tag2, v2, _ = _tlv(seq, p1)
            if tag1 == 0x30 and tag2 == 0x03:   # X.509 SubjectPublicKeyInfo
                _, rsa_seq, _ = _tlv(v2[1:], 0)
            else:                                # PKCS#1 RSAPublicKey
                rsa_seq = v1
            _, vb_n, q = _tlv(rsa_seq, 0)
            _, vb_e, _ = _tlv(rsa_seq, q)
            return _NSRsaKey(int.from_bytes(vb_n, "big"), int.from_bytes(vb_e, "big"))

    class PKCS1_v1_5(object):
        def __init__(self, key):
            self._key = key

        @classmethod
        def new(cls, key):
            return cls(key)

        def encrypt(self, message):
            import os as _os
            if isinstance(message, str):
                message = message.encode("utf-8")
            k = self._key.size
            if len(message) > k - 11:
                raise ValueError("message too long")
            need = k - len(message) - 3
            ps = bytearray()
            while len(ps) < need:
                ps.extend(_os.urandom(need - len(ps)).replace(b"\x00", b""))
            em = b"\x00\x02" + bytes(ps[:need]) + b"\x00" + message
            return pow(int.from_bytes(em, "big"), self._key.e, self._key.n).to_bytes(k, "big")

    class _NSAESCipher(object):
        def __init__(self, key, mode, iv):
            import pyaes
            self._ecb = (mode == AES.MODE_ECB)
            if self._ecb:
                self._enc_c = pyaes.AESModeOfOperationECB(key)
                self._dec_c = pyaes.AESModeOfOperationECB(key)
            else:
                iv = iv if iv is not None else b"\x00" * 16
                self._enc_c = pyaes.AESModeOfOperationCBC(key, iv=iv)
                self._dec_c = pyaes.AESModeOfOperationCBC(key, iv=iv)

        def encrypt(self, data):
            out = []
            for i in range(0, len(data), 16):
                out.append(self._enc_c.encrypt(data[i:i + 16]))
            return b"".join(out)

        def decrypt(self, data):
            out = []
            for i in range(0, len(data), 16):
                out.append(self._dec_c.decrypt(data[i:i + 16]))
            return b"".join(out)

    class AES(object):
        MODE_ECB = 1
        MODE_CBC = 2
        block_size = 16

        @staticmethod
        def new(key, mode, iv=None):
            return _NSAESCipher(key, mode, iv)


try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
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


class _UrlSession(object):
    """★2026-12-19 极简 requests.Session 替代(标准库 urllib 实现)。
    模拟器精简 CPython 缺 urllib3._version 导致 import requests 失败, 脚本曾静默 session=None
    -> 首页返回空被判「空数据」。仅在 requests 不可用时启用, 正常环境仍走 requests.Session。"""
    def __init__(self):
        self.headers = {}

    def _request(self, method, url, headers=None, data=None, timeout=15, **_kw):
        import urllib.request as _ur
        import urllib.error as _ue
        import ssl as _ssl
        hd = {"User-Agent": "okhttp/3.12.1"}
        if self.headers:
            hd.update(self.headers)
        if headers:
            hd.update({k: v for k, v in headers.items() if v is not None})
        body = data
        if isinstance(body, str):
            body = body.encode("utf-8")
        if isinstance(timeout, (tuple, list)):
            timeout = max(timeout) if timeout else 15
        req = _ur.Request(url, data=body, headers=hd, method=method)
        try:
            ctx = _ssl._create_unverified_context()
        except Exception:
            ctx = None
        try:
            resp = _ur.urlopen(req, timeout=timeout, context=ctx)
            status = getattr(resp, "status", None) or getattr(resp, "code", 200)
            content = resp.read()
        except _ue.HTTPError as e:
            status = getattr(e, "code", 0)
            content = e.read() if hasattr(e, "read") else b""
        class _Resp(object):
            pass
        r = _Resp()
        r.status_code = status
        r.content = content or b""
        r.url = url
        try:
            r.text = r.content.decode("utf-8", "replace")
        except Exception:
            r.text = ""
        r.json = lambda: json.loads(r.text)
        def _raise():
            if status >= 400:
                raise RuntimeError("HTTP %s" % status)
        r.raise_for_status = _raise
        return r

    def get(self, url, headers=None, timeout=15, **kw):
        return self._request("GET", url, headers=headers, timeout=timeout, **kw)

    def post(self, url, data=None, headers=None, timeout=15, **kw):
        return self._request("POST", url, headers=headers, data=data, timeout=timeout, **kw)

    def close(self):
        pass


class Spider(BaseSpider):
    CONFIG = {
        "appName": "小苹果",
        "publicKey": "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCduNEnfxGaLuQRk5ABzXHhPV43zi00sCHjLo8BYc+Wi6xXm2b4v0i28Sq4WlNCKhseft9fz8kO/qLr6/022o1RcuOU7e4GFL3U9WnNODwRBYSYWd+K8nqpI/tAUDmZEBGRWqjrc7x6aMl3A+xpnWkLbPCLsuhbuuUE3tv09oeOpwIDAQAB",
        "mSafeCode": "S0VNDTJHOFHHCNMRAW5IV2TOS2PBPQ==",
        "dataIv": "OC1A06E197EF10CF3F6058CA7A803B5E",
        "pkg": "com.juechufsh.android.xpg1",
        "host": "https://xpgandroid03-1372779881.cos.ap-beijing.myqcloud.com/app_xpg_android.txt",
        "vName": "1.0.0.3",
        "from": "4K,蓝光,超清"
    }

    def getName(self):
        return self.cfg.get("appName", "小苹果")

    def init(self, extend=""):
        self.cfg = dict(self.CONFIG)
        if isinstance(extend, str) and '$' in extend:
            path, key = extend.split('$', 1)
            ext = self._load_config(path.strip(), key.strip())
            if isinstance(ext, dict):
                self.cfg.update(ext)
            elif ext:
                self.cfg['host'] = str(ext).strip()
        elif isinstance(extend, dict):
            self.cfg.update(extend)
        elif isinstance(extend, str) and extend.strip():
            try:
                self.cfg.update(json.loads(extend)) if extend.startswith('{') else setattr(self, 'host', extend.strip())
            except:
                self.cfg['host'] = extend.strip()

        self.host = str(self.cfg.get("host", "")).rstrip("/")
        self.public_key = str(self.cfg.get("publicKey", ""))
        self.data_key = str(self.cfg.get("mSafeCode", ""))
        self.data_iv = str(self.cfg.get("dataIv", ""))
        self.common_key = "ed5fdsgucxumegqa"
        self.version = str(self.cfg.get("vName", "3.0.2.1"))
        try:
            self.session = requests.Session() if requests else None
        except Exception:
            self.session = None
        if self.session is None:   # ★2026-12-19 模拟器 requests 不可用(缺 urllib3._version) -> 标准库 urllib 兜底
            self.session = _UrlSession()
        self.dynamic_key = ""

        from_config = self.cfg.get("from", "")
        self.line_order, self.line_block = [], []
        if from_config and '@' in from_config:
            parts = from_config.split('@')
            if parts[0].strip():
                self.line_order = [k.strip() for k in re.split(r',|@@', parts[0]) if k.strip()]
            if len(parts) > 1 and parts[1].strip():
                self.line_block = [k.strip() for k in re.split(r',|@@', parts[1]) if k.strip()]
        elif from_config:
            self.line_order = [k.strip() for k in re.split(r',|@@', from_config) if k.strip()]

        # ★ 懒加载(2026-10-27)：init 绝不发网络请求。
        #   原实现在 init 里做两件事：① host 为 .txt/.json 配置时拉配置取真实域名
        #   ② POST /api/v5/find/app/zone 取动态 RSA 公钥 —— 两者都是纯网络等待，
        #   壳启动时对全部源串行 init，白等一个首屏用不到的源。现全部推迟到首次
        #   真正请求时由 _ensure() 完成；init 只置静态属性 + _ready=False。
        self._ready = False
        self._ensure_tries = 0

    def _ensure(self):
        """幂等预热：解析真实接口域名(.txt/.json 配置) + 取动态 RSA 公钥。
        挂在 homeVideoContent/categoryContent/detailContent/searchContent 首行，
        并在唯一网络出口 _post/_get_json 兜底。失败保留重试(最多 3 次)，之后不再
        反复打(动态密钥缺失时自动回落内置 public_key，行为与原 init 失败一致)。"""
        if self._ready or self._ensure_tries >= 3:
            return self._ready
        self._ensure_tries += 1
        try:
            if self.host and self.session and self.host.endswith(('.txt', '.json')):
                domain = self.session.get(self.host, timeout=12).json().get("domain", "").strip().rstrip("/")
                if domain:
                    self.host = domain
            if not self.host:
                return False
            # ★ 先置位再取密钥：_load_dynamic_key → _post → _ensure，不置位会无限递归
            self._ready = True
            try:
                self._load_dynamic_key()
            except Exception:
                self._ready = False
        except Exception:
            self._ready = False
        return self._ready

    def _load_config(self, config_path, config_key=None):
        try:
            fetcher = self.fetch if hasattr(self, 'fetch') else lambda url, **kw: _net.get(url, timeout=12)
            content = fetcher(config_path, headers={}).text
            try:
                config = json.loads(content)
            except:
                content = re.sub(r'(export\s+default\s+|module\.exports\s*=)|//.*?$|/\*.*?\*/', '', content, flags=re.MULTILINE|re.DOTALL)
                config = json.loads(re.search(r'(\{[\s\S]*\})', content).group(1))
            return config.get(config_key) if config_key else config
        except:
            return None

    def isVideoFormat(self, url):
        return bool(re.search(r"(?i)\.(?:mp4|m3u8|flv|mkv|avi|ts|mov|mpd|m4a|wmv)(?:\?.*)?$", str(url)))

    def manualVideoCheck(self):
        return False

    @staticmethod
    def _varint(value):
        value = int(value)
        out = bytearray()
        while value > 0x7f:
            out.append((value & 0x7f) | 0x80)
            value >>= 7
        out.append(value)
        return bytes(out)

    @classmethod
    def _pb_int(cls, field, value):
        return cls._varint(field << 3) + cls._varint(value)

    @classmethod
    def _pb_bytes(cls, field, value):
        if isinstance(value, str):
            value = value.encode("utf-8")
        return cls._varint((field << 3) | 2) + cls._varint(len(value)) + value

    @staticmethod
    def _read_varint(data, pos):
        value = 0
        shift = 0
        while pos < len(data):
            b = data[pos]
            pos += 1
            value |= (b & 0x7f) << shift
            if not b & 0x80:
                return value, pos
            shift += 7
        raise ValueError("bad protobuf varint")

    @classmethod
    def _pb_parse(cls, data):
        fields = {}
        pos = 0
        while pos < len(data):
            key, pos = cls._read_varint(data, pos)
            field, wire = key >> 3, key & 7
            if wire == 0:
                value, pos = cls._read_varint(data, pos)
            elif wire == 1:
                value = data[pos:pos + 8]
                pos += 8
            elif wire == 2:
                size, pos = cls._read_varint(data, pos)
                value = data[pos:pos + size]
                pos += size
            elif wire == 5:
                value = data[pos:pos + 4]
                pos += 4
            else:
                raise ValueError("unsupported protobuf wire type: %s" % wire)
            fields.setdefault(field, []).append(value)
        return fields

    @staticmethod
    def _first(fields, number, default=b""):
        values = fields.get(number)
        return values[0] if values else default

    @staticmethod
    def _text(value):
        if isinstance(value, bytes):
            return value.decode("utf-8", "ignore")
        return str(value or "")

    @staticmethod
    def _random(length):
        chars = "1234567890ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
        return "".join(random.choice(chars) for _ in range(max(0, length - 1))) + "="

    @staticmethod
    def _check_crypto():
        if AES is None or RSA is None:
            raise RuntimeError("缺少 pycryptodome")

    @classmethod
    def _aes_encrypt_ecb(cls, text, key):
        cls._check_crypto()
        cipher = AES.new(key.encode("utf-8"), AES.MODE_ECB)
        return base64.b64encode(cipher.encrypt(pad(text.encode("utf-8"), AES.block_size))).decode("utf-8")

    @classmethod
    def _aes_decrypt_ecb(cls, text, key):
        cls._check_crypto()
        raw = base64.b64decode(text)
        cipher = AES.new(key.encode("utf-8"), AES.MODE_ECB)
        return unpad(cipher.decrypt(raw), AES.block_size).decode("utf-8", "ignore")

    @classmethod
    def _aes_encrypt_cbc_hex(cls, text, key):
        cls._check_crypto()
        key_b = key.encode("utf-8")
        cipher = AES.new(key_b, AES.MODE_CBC, iv=key_b)
        return cipher.encrypt(pad(text.encode("utf-8"), AES.block_size)).hex()

    @classmethod
    def _rsa_encrypt(cls, text, public_key_b64):
        cls._check_crypto()
        der = base64.b64decode(public_key_b64)
        key = RSA.import_key(der)
        return base64.b64encode(PKCS1_v1_5.new(key).encrypt(text.encode("utf-8"))).decode("utf-8")

    def _device(self):
        uid = uuid.uuid4().hex.upper()
        return {
            "country": "CN", "vName": self.version, "cpuId": "MT6893Z%2FCZA", "young": 0,
            "facturer": "Xiaomi", "pkg": self.cfg.get("pkg", ""), "uuid": uid,
            "resolution": "1080x2272", "mac": "02%3A00%3A00%3A00%3A00%3A00", "abid": "397",
            "model": "M2012K11AC", "plat": "android", "udid": uid, "dpi": "440", "net": "1",
            "lang": "zh", "brand": "Xiaomi", "density": "2.75", "appName": self.cfg.get("appName", "小苹果"),
            "cpu": "arm64-v8a", "chid": "10000", "carrier": "%E8%81%94%E9%80%9A",
            "_vOsCode": 30, "vOs": "11", "v": 1, "tenantId": "",
            "vApp": self.version.replace(".", ""), "device": 0, "androidID": uid.lower()[:16]
        }

    def _public_headers(self, protobuf=True):
        key = self.dynamic_key or self.public_key
        device = self._device()
        timestamp = int(time.time() * 1000)
        random_str = self._random(16)
        vapp = device.get("vApp") or "3019"
        device["sig"] = self._rsa_encrypt(str(timestamp) + random_str + vapp, key)
        device["random_str"] = random_str
        device["timestamp"] = timestamp
        sig23 = self._aes_encrypt_ecb(str(timestamp) + random_str, self.data_iv)
        device["sig2"] = sig23[:8]
        device["sig3"] = sig23[8:]
        params = self._aes_encrypt_cbc_hex(json.dumps(device, ensure_ascii=False, separators=(",", ":")), self.common_key)
        ctype = "application/x-protobuf" if protobuf else "application/json; charset=utf-8"
        accept = "application/x-protobuf" if protobuf else "application/json"
        return {
            "User-Agent": "okhttp/3.12.1", "Accept": accept, "Content-Type": ctype,
            "publicParams": json.dumps({"paramsData": params}, ensure_ascii=False, separators=(",", ":"))
        }

    def _secure_body(self, params):
        timestamp = int(time.time() * 1000)
        random8 = self._random(8)
        fake20 = self._random(20)
        query = "&".join("%s=%s" % (k, v) for k, v in params.items() if v is not None and str(v) != "")
        encrypted = random8 + self._aes_encrypt_ecb(query + str(timestamp), self.data_key)
        return b"".join([
            self._pb_bytes(1, encrypted[:20]), self._pb_bytes(2, encrypted[20:]),
            self._pb_bytes(3, fake20), self._pb_int(4, timestamp), self._pb_bytes(5, random8)
        ])

    def _post(self, path, body):
        self._ensure()  # 兜底：任何网络出口前先确保域名/密钥就绪(拼 URL 之前)
        if not self.session or not self.host:
            raise RuntimeError("接口域名获取失败")
        r = self.session.post(self.host + path, data=body, headers=self._public_headers(True), timeout=18)
        r.raise_for_status()
        return r.content

    def _get_json(self, path):
        self._ensure()  # 兜底：拼 URL 之前确保域名/密钥就绪
        if not self.session or not self.host:
            raise RuntimeError("接口域名获取失败")
        r = self.session.get(self.host + path, headers=self._public_headers(False), timeout=18)
        r.raise_for_status()
        return r.json()

    def _api_data(self, raw):
        return self._first(self._pb_parse(raw), 3, b"")

    def _load_dynamic_key(self):
        timestamp = int(time.time() * 1000)
        random_str = self._random(16)
        sign = self._rsa_encrypt(str(timestamp) + random_str, self.public_key)
        body = b"".join([
            self._pb_int(1, timestamp), self._pb_bytes(2, sign), self._pb_bytes(3, self._random(16)),
            self._pb_bytes(4, random_str), self._pb_bytes(5, self._random(16))
        ])
        data = self._api_data(self._post("/api/v5/find/app/zone", body))
        f = self._pb_parse(data)
        self.dynamic_key = "".join(self._text(self._first(f, n)) for n in (2, 3, 4, 5))

    def _parse_cover(self, raw):
        f = self._pb_parse(raw)
        return {"path": self._text(self._first(f, 1)), "thumb": self._text(self._first(f, 2))}

    # 死图床域名(2026-10-24 实测)：pic.findjs.top —— DNS 正常(162.4.84.247)、目录与无扩展名
    # 路径均 200，但任何图片扩展名(.jpg/.png/.jpeg/.webp/.gif)请求都在连接层被断
    # (RemoteDisconnected)；IP 直连+Host 头同样被断，wsrv.nl(.top 触其 TLD 黑名单策略)/
    # Photon(400)/allorigins(境外 522 也拉不到) 均无法代拉 → 该图床图片服务已死。
    # 命中死域的候选图一律跳过并回退备用字段；全部命中时保留原 URL(站点恢复后可自愈)。
    _DEAD_PIC_HOSTS = ("pic.findjs.top",)

    @staticmethod
    def _pic_host(url):
        m = re.match(r"^https?://([^/]+)", str(url or "").strip(), re.I)
        return m.group(1).lower() if m else ""

    @classmethod
    def _pic_dead(cls, url):
        u = str(url or "").strip()
        # wsrv.nl 包装形态(webp 转 jpg)：解出内层原 URL 再判死域
        if u.lower().startswith("https://wsrv.nl/?url="):
            try:
                from urllib.parse import parse_qs, urlparse
                inner = (parse_qs(urlparse(u).query).get("url") or [""])[0]
                if inner:
                    u = "http://" + inner
            except Exception:
                pass
        h = cls._pic_host(u)
        return bool(h) and any(h == d or h.endswith("." + d) for d in cls._DEAD_PIC_HOSTS)

    @classmethod
    def _pick_pic(cls, *urls):
        """按参序取第一个可用封面：跳过空值与已知死域；全不可用返回首个非空(保留自愈)。"""
        first = ""
        for u in urls:
            if not u:
                continue
            if not first:
                first = u
            if not cls._pic_dead(u):
                return u
        return first

    # 实测(2026-11-10)：nos.netease.com 同一图床混发 jpeg 与 webp，URL 后缀写 .jpg 也可能是
    # webp（215 条抽样里 11 条如此），无法从 URL 判断 -> 该域统一经 wsrv 转 jpg。
    # 实测对原本就是 jpeg 的图同样返回 200 image/jpeg，无副作用（20 条对照全过）。
    _WEBP_MIXED_HOSTS = ("nos.netease.com",)

    @classmethod
    def _norm_pic(cls, url):
        """封面 URL 归一化（2026-11-10 加固）：
        1. 深度反转义 —— 站点对 & 做了**双层**转义(&amp;amp;)，只解一层会残留 &amp;，
           百度 gimg 图床直接 400（215 条抽样中 21 条 = 9.8% 表现为裂图）。循环解到稳定。
        2. 去掉站点自打的失效标记 fragment(...#err) —— fragment 不参与请求，
           但会让 .webp/.jpg 后缀判断错位。
        3. WebP -> wsrv.nl 转 jpg（部分 TVBox/电视盒图片渲染器不显示 webp）。
           命中条件：.webp 后缀 / fmt=webp 参数 / 已知混发 webp 的图床。"""
        if not url:
            return url
        u = str(url).strip()
        for _ in range(4):
            n = html.unescape(u)
            if n == u:
                break
            u = n
        if "#" in u:
            u = u.split("#", 1)[0].strip()
        if not u:
            return u
        if u.startswith("//"):
            u = "https:" + u
        low = u.lower()
        if low.startswith("https://wsrv.nl/") or low.startswith("http://wsrv.nl/"):
            return u
        need_jpg = (low.endswith(".webp") or ".webp?" in low
                    or "fmt=webp" in low
                    or any(h in low for h in cls._WEBP_MIXED_HOSTS))
        if need_jpg:
            no_scheme = re.sub(r"^https?://", "", u)
            return "https://wsrv.nl/?url=" + quote(no_scheme, safe="") + "&output=jpg"
        return u

    def _parse_drama(self, raw):
        f = self._pb_parse(raw)
        cover = self._parse_cover(self._first(f, 2, b"")) if self._first(f, 2, b"") else {}
        return {
            "vod_id": str(self._first(f, 3, 0)), "vod_name": self._text(self._first(f, 5)),
            "vod_pic": self._norm_pic(self._pick_pic(cover.get("thumb"), cover.get("path"))), "vod_remarks": self._text(self._first(f, 13)),
            "vod_year": str(self._first(f, 14, "")), "vod_area": self._text(self._first(f, 1))
        }

    def _parse_drama_page(self, raw):
        page = self._pb_parse(self._api_data(raw))
        return [self._parse_drama(v) for v in page.get(1, [])]

    def _live_pic(self, vod_id):
        """列表封面命中死图床时，用详情接口的备用封面字段(path/thumb)补活图。
        实测 detail 的 cover 常带列表没有的活字段(如腾讯 gtimg 缩略图)；
        结果带 5 分钟 TTL 缓存，避免同页/翻页重复请求。"""
        key = str(vod_id or "")
        if not key:
            return ""
        now = time.time()
        cache = getattr(self, "_lp_cache", None) or {}
        ent = cache.get(key)
        if ent and now - ent[0] < 300:
            return ent[1]
        pic = ""
        try:
            raw = self._post("/api/proto/v5/drama/getDetail", self._secure_body({"id": key}))
            f = self._pb_parse(self._api_data(raw))
            cover_raw = self._first(f, 2, b"")
            if cover_raw:
                cover = self._parse_cover(cover_raw)
                cand = self._pick_pic(cover.get("path"), cover.get("thumb"))
                if cand and not self._pic_dead(cand):
                    pic = cand
        except Exception:
            pic = ""
        cache[key] = (now, pic)
        self._lp_cache = cache
        return pic

    def _fix_dead_pics(self, lst, limit=5):
        """列表返回前：封面命中死图床的条目用详情接口补活图(每页最多 limit 条，失败静默保留原 URL)。"""
        fixed = 0
        for v in lst or []:
            if fixed >= limit:
                break
            pic = v.get("vod_pic")
            vid = v.get("vod_id")
            if not pic or not vid or not self._pic_dead(pic):
                continue
            try:
                alt = self._live_pic(vid)
            except Exception:
                alt = ""
            if alt:
                v["vod_pic"] = self._norm_pic(alt)
                fixed += 1
        return lst

    def _parse_video(self, raw):
        f = self._pb_parse(raw)
        return {
            "title": self._text(self._first(f, 2)), "path": self._text(self._first(f, 4)),
            "source": self._text(self._first(f, 9)), "source_cn": self._text(self._first(f, 10))
        }

    def _is_match_line(self, line_name, keyword):
        name = line_name.strip().lower()
        key = keyword.strip()
        try:
            if key.startswith('/') and key.endswith('/'):
                return bool(re.search(key[1:-1], name, re.IGNORECASE))
        except:
            pass
        return key.lower() in name

    def _sort_and_filter_lines(self, lines):
        if not lines:
            return lines
        # 死线路来源: videoUsableUrl 对 source=vwnet 只回占位符 "vwnet-<hash>"(无协议
        # 无域名, 2026-10-24 两部剧实测), 壳播放必失败并自动跳下一集 -> 源侧直接过滤,
        # 不让壳选到; 若过滤后为空(该剧只剩此线路)则不过滤, 保留选择权。
        try:
            kept = [l for l in lines if "vwnet" not in str(l.get("name", "")).lower()]
            if kept:
                lines = kept
        except Exception:
            pass
        if self.line_block:
            filtered = [l for l in lines if not any(self._is_match_line(l['name'], kw) for kw in self.line_block)]
            lines = filtered
        if self.line_order:
            sorted_lines = []
            remaining = lines[:]
            for keyword in self.line_order:
                matched, unmatched = [], []
                for line in remaining:
                    (matched if self._is_match_line(line['name'], keyword) else unmatched).append(line)
                sorted_lines.extend(matched)
                remaining = unmatched
            lines = sorted_lines + remaining
        return lines

    def _build_filters(self, conver_url):
        """按分类自带的筛选区配置生成 filters(站点网页/APP 筛选面板同源)
        converUrl 字段: class/area/lang/year/star/director/state/version
        实测生效的才下发: class/area/lang/year/director
        实测无效(传与不传返回完全一致, 静默忽略): star/state/version —— 一律丢弃
        """
        try:
            cfg = json.loads(conver_url) if isinstance(conver_url, str) else (conver_url or {})
        except:
            return []
        if not isinstance(cfg, dict):
            return []
        groups = []
        # (converUrl 字段名, 显示名)
        for key, name in (("class", "类型"), ("area", "地区"), ("lang", "语言"),
                          ("year", "年份"), ("director", "导演")):
            values = [v.strip() for v in str(cfg.get(key, "")).split(",") if v.strip()]
            if not values:
                continue
            groups.append({"key": key, "name": name,
                           "value": [{"n": "全部", "v": ""}] + [{"n": v, "v": v} for v in values]})
        # 排序实测仅 最新/最热/好评 三个取值互相不同, 其余(评分/hot/score 等)均为服务端兜底排序
        groups.append({"key": "orderBy", "name": "排序", "value": [
            {"n": "最新", "v": "最新"}, {"n": "最热", "v": "最热"}, {"n": "好评", "v": "好评"}]})
        return groups

    def homeContent(self, filter):
        self._ensure()
        result = {"class": [], "list": [], "filters": {}}
        try:
            now = time.time()
            ck = str(filter or '')
            ent = _HOME_CLS.get(ck)
            if ent and now - ent[0] < _HOME_CLS_TTL and ent[1] and ent[1].get("class"):
                # 分类 + 筛选器是站点结构，短时间内不会变；但每次进源都要 8 个分类
                # 逐个取 converUrl 重建一遍（实测 0.55s，冷启动可达 2.4s），故加短 TTL。
                # ★ 首页推荐不走缓存：那是内容, 缓存久了首页就不更新了。
                cached = ent[1]
                result["class"] = cached["class"]
                result["filters"] = cached["filters"]
            else:
                obj = self._get_json("/api/v3/drama/getCategory?orderBy=type_id")
                classes, filters = [], {}
                for item in obj.get("data") or []:
                    name = str(item.get("name", ""))
                    if name == "公告":
                        continue
                    tid = str(item.get("id", ""))
                    if not tid:
                        continue
                    # typePid != 0 = 直播(20)的子分类（CCTV=21 / 地方卫视=22）：无独立内容接口，
                    # 单独按 typeId 查 drama/category 恒返回 200+空；其频道已由「直播」分类的
                    # class 筛选(CCTV/地方卫视) 覆盖 → 不进分类栏，避免出现点了空白的死分类。
                    try:
                        pid = int(item.get("typePid") or 0)
                    except Exception:
                        pid = 0
                    if pid != 0:
                        continue
                    classes.append({"type_id": tid, "type_name": name})
                    # 直播类目、4K专区(精选区块、无服务端排序) 实测筛选无意义, 不给筛选器
                    if name == "直播" or tid == "23":
                        continue
                    groups = self._build_filters(item.get("converUrl"))
                    if groups:
                        # key 必须是字符串 tid, 且与 class 里的 tid 一一对应, 否则壳取不到
                        filters[tid] = groups
                result["class"] = classes
                result["filters"] = filters
                if classes:
                    _HOME_CLS[ck] = (now, {"class": classes, "filters": filters})
        except:
            pass
        # 顺带把首页推荐一起返回，便于壳直接展示（失败不影响分类）
        try:
            result["list"] = (self.homeVideoContent() or {}).get("list") or []
        except:
            result["list"] = []
        return result

    def homeVideoContent(self):
        self._ensure()
        try:
            obj = self._get_json("/api/ex/v3/security/tag/list")
            data = obj.get("data", "")
            if data and isinstance(data, str):
                stripped = data.strip()
                if stripped and stripped[0] not in ('[', '{'):
                    data = self._aes_decrypt_ecb(data, self.data_key)
                    data = self._aes_decrypt_ecb(data, self.data_iv)
            arr = json.loads(data) if isinstance(data, str) else data
            videos = []
            for block in arr or []:
                for section in block.get("sections") or []:
                    for vod in section.get("vodList") or []:
                        ci = vod.get("coverImage") or {}
                        pic = self._pick_pic(ci.get("path"), ci.get("thumbnailPath"))
                        videos.append({"vod_id": str(vod.get("id", "")), "vod_name": vod.get("name", ""), "vod_pic": self._norm_pic(pic), "vod_remarks": vod.get("remark", "")})
            return {"list": videos}
        except:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        self._ensure()
        ext = extend or {}
        # ★ 4K专区(tid=23)：服务端 drama/category 对该分类恒返回 ApiResult{200}+空data
        #   （站点把 4K 内容放在首页「4K大片/4K好剧」人工精选区块 from=manual 下发），
        #   故改从精选区块取，实测 20 条且详情/播放正常，并按 limit 切片支持翻页。
        if str(tid) == "23":
            return self._four_k_content(pg)
        params = {
            "pagesize": "21",
            "typeId1": str(tid),
            "page": str(pg),
            # 仅下发实测生效的参数; vodStar/vodState/vodVersion 实测被静默忽略, 不下发
            "vodOrderBy": ext.get("orderBy") or "最新",
            "vodClass": ext.get("class", ""),
            "vodArea": ext.get("area", ""),
            "vodLang": ext.get("lang", ""),
            "vodYear": ext.get("year", ""),
            "vodDirector": ext.get("director", "")
        }
        try:
            raw = self._post("/api/proto/v5/drama/category", self._secure_body(params))
            f = self._pb_parse(self._api_data(raw))
            dramas = []
            for item in f.get(1, []):
                if not isinstance(item, bytes):
                    continue
                df = self._pb_parse(item)
                pic = ""
                cover_raw = self._first(df, 2, b"")
                if cover_raw:
                    cf = self._pb_parse(cover_raw)
                    for vals in cf.values():
                        for v in vals:
                            t = self._text(v)
                            t = re.sub(r'^[^h]*', '', t)
                            if t.startswith('http') and not self._pic_dead(t):
                                pic = t
                                break
                        if pic:
                            break
                dramas.append({
                    "vod_id": str(self._first(df, 3, 0)),
                    "vod_name": self._text(self._first(df, 5)),
                    "vod_pic": self._norm_pic(pic),
                    "vod_remarks": self._text(self._first(df, 13))
                })
            # field 16 = 筛选后的总条数; 本页不足每页上限时 pagecount 收敛为当前页
            total = int(self._first(f, 16, 0))
            pagecount = int(pg)
            if len(dramas) >= 21 and total > 0:
                pagecount = (total + 20) // 21
            # 封面命中死图床(pic.findjs.top 图片服务已死)的条目用详情接口补活图
            try:
                self._fix_dead_pics(dramas)
            except Exception:
                pass
            return {"list": dramas, "page": int(pg), "pagecount": pagecount, "limit": 21, "total": total}
        except:
            return {"list": [], "page": int(pg or 1), "pagecount": 0, "limit": 21, "total": 0}

    def _four_k_items(self):
        """4K专区内容源：首页精选区块「4K大片/4K好剧」(from=manual)。
        drama/category 对 tid=23 恒返回空，改用这里；带 5 分钟 TTL 缓存，翻页不重复请求。"""
        now = time.time()
        cache = getattr(self, "_fk_cache", None)
        if cache and now - cache[0] < 300:
            return cache[1]
        items = []
        try:
            obj = self._get_json("/api/ex/v3/security/tag/list")
            data = obj.get("data", "")
            if isinstance(data, str) and data and data.strip() and data.strip()[0] not in ('[', '{'):
                data = self._aes_decrypt_ecb(data, self.data_key)
                data = self._aes_decrypt_ecb(data, self.data_iv)
            arr = json.loads(data) if isinstance(data, str) else data
            for block in arr or []:
                for sec in block.get("sections") or []:
                    sname = str(sec.get("sectionName") or "")
                    if "4K" not in sname and "4k" not in sname:
                        continue
                    for vod in sec.get("vodList") or []:
                        ci = vod.get("coverImage") or {}
                        pic = self._pick_pic(ci.get("path"), ci.get("thumbnailPath"))
                        items.append({
                            "vod_id": str(vod.get("id", "")),
                            "vod_name": vod.get("name", ""),
                            "vod_pic": self._norm_pic(pic),
                            "vod_remarks": vod.get("remark", "")
                        })
        except Exception:
            items = []
        self._fk_cache = (now, items)
        return items

    def _four_k_content(self, pg):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        limit = 21
        items = self._four_k_items()
        total = len(items)
        start = (pg - 1) * limit
        dramas = items[start:start + limit]
        # 空页且 pg>1 回退一页；本页不足每页上限即最后一页(pagecount 收敛为当前页)
        if not dramas and pg > 1:
            pg -= 1
            start = (pg - 1) * limit
            dramas = items[start:start + limit]
        pagecount = (total + limit - 1) // limit if total else 1
        if len(dramas) < limit:
            pagecount = pg
        # 封面命中死图床的条目(如峡谷 path/thumb 双挂)用详情接口补活图
        try:
            self._fix_dead_pics(dramas)
        except Exception:
            pass
        return {"list": dramas, "page": pg, "pagecount": max(pagecount, pg), "limit": limit, "total": total}

    def detailContent(self, ids):
        self._ensure()
        try:
            raw = self._post("/api/proto/v5/drama/getDetail", self._secure_body({"id": str(ids[0])}))
            f = self._pb_parse(self._api_data(raw))
            cover_raw = self._first(f, 2, b"")
            cover = self._parse_cover(cover_raw) if cover_raw else {}
            sources = {}
            for item in f.get(29, []):
                video = self._parse_video(item)
                quality = video.get("source_cn", "") or video.get("source", "") or "未知"
                source = video.get("source", "") or ""
                # 线路名按真实取源: qq/mgtv/bilibili 等 source 是五大平台官网网页,
                # 统一改名成平台标准名(与 _playlines.OFFICIAL_KEYS 对齐, 不占 5 条配额)
                _PLAT_SRC = {"qq": "腾讯视频", "qiyi": "爱奇艺", "iqiyi": "爱奇艺",
                             "youku": "优酷", "mgtv": "芒果TV",
                             "bilibili": "bilibili", "bili": "bilibili"}
                _sl = (source or "").lower()
                if _sl in _PLAT_SRC:
                    line_name = _PLAT_SRC[_sl]
                else:
                    line_name = f"{quality} ({source})" if source and quality != source else quality
                # 真实取源(2026-11-28): bfzym3u8 实测 p.bvvvvvvv7f.com = 暴风资源
                if _sl in ('bfzym3u8', 'bfzy'):
                    line_name = '暴风资源'
                path = video["path"]
                if not self.isVideoFormat(path):
                    token = base64.b64encode(json.dumps({"vodPlayFrom": video["source"], "playUrl": path}, ensure_ascii=False, separators=(",", ":")).encode()).decode()
                else:
                    token = path
                sources.setdefault(line_name, []).append((video["title"] or "播放") + "$" + token)
            
            lines = [{"name": name, "urls": urls} for name, urls in sources.items()]
            lines = self._sort_and_filter_lines(lines)
            play_from = "$$$".join([line["name"] for line in lines])
            play_url = "$$$".join(["#".join(line["urls"]) for line in lines])
            
            vod = {
                "vod_id": str(ids[0]), "vod_name": self._text(self._first(f, 9)),
                "vod_pic": self._norm_pic(self._pick_pic(cover.get("path"), cover.get("thumb"))),
                "vod_actor": self._text(self._first(f, 25)), "vod_director": self._text(self._first(f, 12)),
                "vod_area": self._text(self._first(f, 1)), "vod_year": str(self._first(f, 18, "")),
                "vod_remarks": self._text(self._first(f, 26)), "vod_content": self._text(self._first(f, 6)),
                "vod_play_from": play_from, "vod_play_url": play_url
            }
            return {"list": [vod]}
        except:
            return {"list": []}

    def searchContent(self, key, quick, pg="1"):
        self._ensure()
        try:
            raw = self._post("/api/proto/v5/drama/search", self._secure_body({"searchKeys": key, "page": str(pg), "pagesize": "21"}))
            results = self._parse_drama_page(raw)
            # 只取第一个搜索结果，确保精准匹配
            if results:
                try:
                    self._fix_dead_pics(results, limit=1)
                except Exception:
                    pass
                return {"list": [results[0]]}
            return {"list": []}
        except:
            return {"list": []}

    def _playerContent_raw(self, flag, id, vipFlags):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        try:
            if self.isVideoFormat(id):
                return {"parse": 0, "url": id, "header": {}}
            params = json.loads(base64.b64decode(id).decode("utf-8"))
            raw = self._post("/api/proto/v5/videoUsableUrl", self._secure_body(params))
            f = self._pb_parse(self._api_data(raw))
            headers = {}
            for entry in f.get(6, []):
                ef = self._pb_parse(entry)
                k, v = self._text(self._first(ef, 1)), self._text(self._first(ef, 2))
                if k:
                    headers[k] = v
            _final_url = self._text(self._first(f, 1))
            # 平台官网正片页(非媒体直链)必须走解析接口, 否则壳直接播网页必失败
            _OFFICIAL_HOST = ("v.qq.com", "iqiyi.com", "youku.com", "mgtv.com", "bilibili.com")
            _need_parse = any(h in _final_url for h in _OFFICIAL_HOST) and not re.search(
                r"\.(m3u8|mp4|flv|ts|mov)(?:\?|$)", _final_url, re.I)
            return {"parse": 1 if _need_parse else 0, "url": _final_url, "header": headers}
        except:
            return {"parse": 1, "url": id, "header": {}}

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
        # URL 形态校验: 个别线路(vwnet)会回 "vwnet-<hash>" 占位符(无协议无域名),
        # 当直链下发壳必播放失败并自动跳下一集 -> 识别后回落 parse=1 且不入缓存
        try:
            if isinstance(_res, dict) and _res.get('parse') == 0:
                _u = str(_res.get('url') or '')
                _lu = _u.lower()
                if not (_lu.startswith('http://') or _lu.startswith('https://')):
                    _res = {"parse": 1, "url": str((args[1] if len(args) > 1 else kwargs.get('id')) or ''), "header": {}}
                else:
                    self._play_cache_put(_pk, _res)
        except Exception:
            pass
        return _res
    # ==================== 播放结果短 TTL 缓存(2026-10-24 存优, 对齐影探 _play_cache) ====================
    _PLAY_CACHE_TTL = 120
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
        # 时效签名URL不入缓存: qiyi 腾讯云COS预签名 Expires≈拉取+90s(过期即404),
        # 缓存120s会让重进同一集拿到死链 -> 播放失败跳下一集(2026-10-24实测)
        try:
            _u = str((val or {}).get('url') or '')
            if _u:
                _q = _u.split('?', 1)[1] if '?' in _u else ''
                _qn = _q.split('&') if _q else []
                _sig = ('expires', 'auth_key', 'token', 'sign', 'sig', 'signature',
                        'qd_k', 'qd_p', 'accesskey', 'accesskeyid', 'x-tx-sign')
                for _p in _qn:
                    _k = _p.split('=', 1)[0].strip().lower()
                    if _k in _sig:
                        return
        except Exception:
            pass
        if len(self._play_cache) >= self._PLAY_CACHE_MAX:
            for old in list(self._play_cache.keys())[:self._PLAY_CACHE_MAX // 4]:
                self._play_cache.pop(old, None)
        self._play_cache[key] = (time.time(), val)

    def localProxy(self, param):
        return [404, "text/plain", "", None]

    def destroy(self):
        if self.session:
            try:
                self.session.close()
            except:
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
# 分类 + 筛选器短 TTL 缓存（见 homeContent；首页推荐是内容，不入缓存）
_HOME_CLS = {}
_HOME_CLS_TTL = 600.0

_LQ_CACHE = {}
_LQ_CACHE_MAX = 600          # 探测结果上限，超出按插入顺序淘汰最早的 1/4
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
            # 容量上限：长期收看会不断累积「线路名+播放id」条目，不设限就是内存泄漏
            if len(_LQ_CACHE) > _LQ_CACHE_MAX:
                for _old in list(_LQ_CACHE.keys())[:_LQ_CACHE_MAX // 4]:
                    _LQ_CACHE.pop(_old, None)
            _LQ_CACHE[ck] = dict(info[i])
        except Exception:
            pass

    import time as _lq_time
    # 只对"名称档位"最高的前 6 条做实测（真 4K 一般名字就带 4K，必在探测范围内），
    # 其余按名称档位排在后面，避免线路多时详情等太久
    cand = sorted(range(n), key=lambda i: (-_lq_name_tier(frms[i], True), i))[:6]
    # ★ 已探测过的线路直接沿用缓存结果，不再重复联网（第二次进同一详情基本全命中，
    #   此时一个线程都不用起）。注意必须在这里把缓存值回填到 info，否则这些线路会
    #   退化成「按名称档位兜底」排序，导致第二次进详情的线路顺序跟第一次不一样。
    def _ck(i):
        try:
            return (frms[i], urls[i].split('#')[0].split('$')[-1])
        except Exception:
            return None
    todo = []
    for i in cand:
        ck = _ck(i)
        ent = _LQ_CACHE.get(ck) if ck else None
        if ent:
            for _k in ('w', 'bw', 'bps', 'codec', 'np'):
                info[i][_k] = ent.get(_k, info[i].get(_k, 0))
        else:
            todo.append(i)
    ths = []
    for i in todo:
        t = threading.Thread(target=work, args=(i,))
        t.daemon = True
        try:
            t.start()
            ths.append(t)
        except Exception:
            work(i)
    # 总时限 3.5 秒（不是每线程各 3.5 秒），超时未返回的线路自动回退到名称档位。
    # ★ 别再往下压：实测 6 条线路并发探测通常 1.1~1.2s 就全部返回，预算基本用不满；
    #   压到 1.2s 只会让慢网络时部分线路缺实测数据 -> 下一次进详情顺序又不一样，
    #   省不下时间反而换来「同一部剧两次进去线路排序不同」的困惑。
    _lq_dl = _lq_time.time() + 3.5
    for t in ths:
        t.join(max(0.05, _lq_dl - _lq_time.time()))
    keys = [_lq_key(frms[i], info[i].get('w', 0), info[i].get('bw', 0),
                    info[i].get('bps', 0), info[i].get('codec', ''),
                    info[i].get('np', 0)) for i in range(n)]
    order = sorted(range(n), key=lambda i: (keys[i], i))
    return [frms[i] for i in order], [urls[i] for i in order]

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
            nf, nu = _lq_sort(sp, frms, urls)
            v['vod_play_from'] = '$$$'.join(nf)
            v['vod_play_url'] = '$$$'.join(nu)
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

# ==== TEMP DEBUG (verify fallback in emulator) ====
def _dbg_write(msg):
    try:
        with open("/data/data/com.pilipala.marcomovie/files/dbg_fb.log", "a", encoding="utf-8") as f:
            f.write(str(msg) + chr(10))
    except Exception:
        pass

_orig_homeContent = Spider.homeContent

def _dbg_homeContent(self, filter):
    _dbg_write("==== " + type(self).__name__ + " dbg begin ====")
    try:
        import sys as _s
        _dbg_write("py=" + _s.version.split()[0])
    except Exception as e:
        _dbg_write("py ERR " + repr(e))
    try:
        import pyaes as _pa
        _dbg_write("pyaes OK " + str(getattr(_pa, "VERSION", "?")))
    except Exception as e:
        _dbg_write("pyaes ERR " + repr(e))
    try:
        import requests as _rq
        _dbg_write("requests=" + repr(_rq))
    except Exception as e:
        _dbg_write("requests ERR " + repr(e))
    _dbg_write("AES=%r RSA=%r PK=%r" % (AES, RSA, PKCS1_v1_5))
    _dbg_write("session=%r" % (type(self.session),))
    try:
        self._ensure()
        _dbg_write("ensure ok host=%s ready=%s" % (getattr(self, "host", None), getattr(self, "_ready", None)))
    except Exception:
        import traceback
        _dbg_write("ensure EXC " + traceback.format_exc())
    try:
        obj = self._get_json("/api/v3/drama/getCategory?orderBy=type_id")
        _dbg_write("get_json ok type=%s keys=%s" % (type(obj).__name__, list(obj.keys()) if isinstance(obj, dict) else "-"))
    except Exception:
        import traceback
        _dbg_write("get_json EXC " + traceback.format_exc())
    try:
        hv = self.homeVideoContent()
        _dbg_write("homeVideoContent list=%d" % len((hv or {}).get("list") or []))
    except Exception:
        import traceback
        _dbg_write("homeVideoContent EXC " + traceback.format_exc())
    r = _orig_homeContent(self, filter)
    _dbg_write("homeContent result class=%d list=%d" % (len(r.get("class") or []), len(r.get("list") or [])))
    return r

Spider.homeContent = _dbg_homeContent
