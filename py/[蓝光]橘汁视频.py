# -*- coding: utf-8 -*-
"""
橘汁（4K追剧接口，juziappcc.hzhcbkj.cn）默影视 / TVBox Python 源

来源：从同名 Flutter APP 的 assets/plugins/zhuiju.js 与 index.json 还原。
这是协议最重的一个源，三件特殊之处：
  1. 请求体是 protobuf 帧，里面裹 AES-256-ECB 加密的 "k=v&..." 串；
  2. 请求头 publicParams 里带 RSA(PKCS#1 v1.5) 签名 + AES 分段签名；
  3. 响应体是 protobuf 二进制，要自己解。

手机端容器没有 Crypto / cryptography，所以这里全部用纯 Python 内联实现：
  AES-256-ECB、RSA 加密、varint/protobuf 读写，都只用标准库。

坑（已在源码注释里标出）：
  - 时间戳只能取一次：header.timestamp 必须等于 body 里的 ts，
    分别取会差几十毫秒，服务端判重放，表现为“所有分类全空且不报错”。
  - 列表与详情的 protobuf 字段号是两套编号，不能混用。
  - 封面在嵌套消息的字段 2（字段 1 是空的）。

extend 支持：
  空字符串                     -> https://juziappcc.hzhcbkj.cn
  "http://xxx.cn"              -> 自定义域名
  {"host": "http://xxx.cn"}    -> 同上

挂载示例（gyys 本地包 sites）：
  {"name": "橘汁", "type": 3, "api": "./py/橘汁.py",
   "searchable": 1, "quickSearch": 0, "filterable": 0, "ext": ""}
"""

import base64
import hashlib
import json
import os
import random
import ssl
import string
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

DEFAULT_HOST = "https://gdsaj.hzhcbkj.cn"

HOST_FALLBACKS = [
    "https://gdsaj.hzhcbkj.cn",
    "https://juziappcc.hzhcbkj.cn",
    "http://juziappcc.hzhcbkj.cn",
    "http://juziapp.hzhcbkj.cn",
    "https://juzhi777.app",
]

# 站点前置 TencentEdgeOne（猫云页）频率防护（#190，2026-12-13 实测）：
#   正常请求 → 短时间十几~几十次连续 detail → 988B JS 混淆挑战页（`_0x649a`）
#   → 继续打 → HTTP 567 + 「抱歉,您没有权限访问此页面」，冷却 60~90s 自动恢复。
# 脚本表现：挑战页被当成 protobuf 解 → code=-1 → 详情空 / 播放空，用户侧就是「加载失败」。
BLOCK_COOLDOWN = 20.0          # 命中拦截后这段时间只打主域 + 短超时，别再换 host 放大触发
BLOCK_RETRY_DELAY = 1.2        # 命中当次退避一次再试（同 host）
# 只回「播放令牌」不吐直链的密文线路前缀（站点 APP 私有播放器才解得开）
TOKEN_PREFIX = ("JD-", "PAN0-", "PAN1-", "PAN2-", "PAN3-")


def _is_block_page(code, payload):
    """识别 EdgeOne/猫云 拦截页 与 JS 挑战页（既不是业务错误，也不是 protobuf）"""
    try:
        if code in (403, 429, 567):
            return True
        if code != 200 or not payload:
            return False
        head = payload[:2048]
        if head[:1] != b"<":
            return False
        return (b"maoyun" in head or b"TencentEdgeOne" in head or b"_0x" in head
                or "没有权限".encode("utf-8") in head
                or b"<title>403" in head)
    except Exception:
        return False


def _is_token_path(path):
    """path 是否「播放令牌」而非直链"""
    text = str(path or "")
    if not text or text.startswith("http"):
        return False
    return text.startswith(TOKEN_PREFIX)

# APP 内置常量
# 2026-12-26：juziappcc 已 502 下线 → 主域切回 gdsaj，并改走新版 APP(v3.0.2.6) 协议：
# 先 /api/ex/v3/user/register|login 拿 token，再 /api/v5/find/app/zone 用 RSA1 换二级 RSA2 公钥，
# 业务接口 publicParams 用 RSA2 签名 + AES(SAFE_KEY) 分段，请求体用 SAFE_CODE_APP 二次加密。
SAFE_KEY = "OC1A06E197EF10CF3F6058CA7A803B5E"
SAFE_CODE_APP = "SGNWTJHSK05SU3NBSLJQSELXREFRPT0="
RSA1_N = ("abf12cd9863632fabb326b52b4f6df1dd8ae74a56168064814a8ca4a3a25bedc"
          "811529de1e4ddbe0f5148e8d0f36932a4be91f419ec9ab4b557cb383d50f08d06"
          "d4b588533cf0bd1f3d7aa98eeba43ea6d1ddafaf4f7f529590e6e3b2f4f474413"
          "aec8a8bde67e0c87bd8dcdc2fb3042bbf919498fd1f2cb702688a2b648b783")
RSA1_E = 65537
APP_PKG = "com.exxammpea.a1"
APP_VC = "3026"
APP_VNAME = "3.0.2.6"

ALNUM = string.ascii_letters + string.digits

CATEGORIES = [
    ("home", "推荐"),
    ("21", "电视剧"),
    ("20", "电影"),
    ("22", "综艺"),
    ("23", "动漫"),
    ("24", "短剧"),
    ("25", "直播"),
    ("26", "漫剧"),
]

SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _t(value, default=""):
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _token(length):
    return "".join(random.choice(ALNUM) for _ in range(length - 1)) + "="


# ====================================================================== 纯 Python AES

def _xtime(value):
    value <<= 1
    if value & 0x100:
        value = (value ^ 0x11b) & 0xff
    return value & 0xff


def _gmul(a, b):
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = _xtime(a)
        b >>= 1
    return result


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    words = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = list(words[i - 1])
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [SBOX[one] for one in temp]
            temp[0] ^= RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            temp = [SBOX[one] for one in temp]
        words.append([words[i - nk][j] ^ temp[j] for j in range(4)])
    return [sum(words[4 * r:4 * r + 4], []) for r in range(nr + 1)], nr


def _encrypt_block(block, round_keys, nr):
    state = [block[i] ^ round_keys[0][i] for i in range(16)]
    for rnd in range(1, nr + 1):
        state = [SBOX[one] for one in state]
        state = [state[(i + 4 * (i % 4)) % 16] for i in range(16)]
        if rnd != nr:
            mixed = [0] * 16
            for col in range(4):
                a = state[4 * col:4 * col + 4]
                mixed[4 * col + 0] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
                mixed[4 * col + 1] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
                mixed[4 * col + 2] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
                mixed[4 * col + 3] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)
            state = mixed
        state = [state[i] ^ round_keys[rnd][i] for i in range(16)]
    return bytes(state)


def aes_ecb(key, data):
    """AES-256-ECB + PKCS7，对应 host.aesEcbEncrypt(keyFmt=utf8, outFmt=base64)。"""
    raw = key.encode("utf-8")
    pad = 16 - len(data) % 16
    data = data + bytes([pad]) * pad
    round_keys, nr = _expand_key(raw)
    out = bytearray()
    for start in range(0, len(data), 16):
        out += _encrypt_block(data[start:start + 16], round_keys, nr)
    return bytes(out)


def aes_b64(key, plain):
    return base64.b64encode(aes_ecb(key, plain.encode("utf-8"))).decode("ascii")


def _rsa_pkcs1_b64(n, e, msg):
    """RSA PKCS#1 v1.5 加密，返回 base64，对应 host.rsaEncrypt(nHex, e, data)。"""
    k = (n.bit_length() + 7) // 8
    msg = msg if isinstance(msg, bytes) else str(msg).encode("utf-8")
    if len(msg) > k - 11:
        raise ValueError("rsa msg too long")
    padding = bytearray()
    while len(padding) < k - len(msg) - 3:
        byte = os.urandom(1)[0]
        if byte:
            padding.append(byte)
    block = b"\x00\x02" + bytes(padding) + b"\x00" + msg
    cipher = pow(int.from_bytes(block, "big"), e, n)
    return base64.b64encode(cipher.to_bytes(k, "big")).decode("ascii")


def _der_read(buf, i):
    tag = buf[i]
    i += 1
    ln = buf[i]
    i += 1
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(buf[i:i + n], "big")
        i += n
    return tag, buf[i:i + ln], i + ln


def _rsa_key_from_der(der_b64):
    """解析 SubjectPublicKeyInfo / RSAPublicKey（X.509 DER base64）→ (n, e)。"""
    der = base64.b64decode(der_b64)
    tag, seq, _ = _der_read(der, 0)
    if tag != 0x30:
        raise ValueError("bad rsa key")
    i = 0
    _, _first, i = _der_read(seq, i)
    if i >= len(seq):
        raise ValueError("bad rsa key")
    t2, second, _ = _der_read(seq, i)
    if t2 == 0x03:
        _, rs, _ = _der_read(second[1:], 0)
    elif t2 == 0x30:
        rs = second
    else:
        raise ValueError("bad rsa key")
    j = 0
    _, nb, j = _der_read(rs, j)
    _, eb, _ = _der_read(rs, j)
    return int.from_bytes(nb, "big"), int.from_bytes(eb, "big")


# ====================================================================== protobuf

def _varint(value):
    out = bytearray()
    value = int(value)
    while True:
        byte = value & 0x7f
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _f_str(no, value):
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return _varint(no * 8 + 2) + _varint(len(raw)) + raw


def _f_int(no, value):
    return _varint(no * 8) + _varint(value)


def pb_fields(data):
    """极简 protobuf 读取：只处理 varint / bytes / fixed32 / fixed64。"""
    out = {}
    pos = 0
    total = len(data)

    def read_var():
        nonlocal pos
        result = 0
        shift = 0
        while pos < total and shift < 70:
            byte = data[pos]
            pos += 1
            result += (byte & 127) << shift
            if not byte & 128:
                return result
            shift += 7
        return result

    while pos < total:
        tag = read_var()
        no = tag >> 3
        wire = tag & 7
        if no == 0:
            break
        if wire == 0:
            out.setdefault(no, []).append(read_var())
        elif wire == 2:
            length = read_var()
            if length < 0 or pos + length > total:
                break
            out.setdefault(no, []).append(data[pos:pos + length])
            pos += length
        elif wire == 5:
            pos += 4
        elif wire == 1:
            pos += 8
        else:
            break
    return out


def _first(fields, no):
    values = fields.get(no)
    return values[0] if values else None


def _text(value):
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    return value.decode("utf-8", "replace")


def _str(fields, no):
    return _text(_first(fields, no))


def _int(fields, no, default=0):
    value = _first(fields, no)
    return default if value is None else int(value)


def _cover(seg):
    """CoverImage：地址在字段 2，字段 1 可能为空；两个都试。"""
    if not seg:
        return ""
    fields = pb_fields(seg)
    url = _str(fields, 2)
    return url or _str(fields, 1)


def _strip(text):
    import re
    out = str(text or "").replace("<br/>", "\n").replace("<br>", "\n")
    out = re.sub(r"<[^>]*>", "", out)
    out = (out.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
              .replace("&nbsp;", " ").replace("&amp;", "&"))
    return out.strip()


# ====================================================================== 签名

def _rnd_str(length):
    """与 APP 对齐的随机串：length-1 位随机字母数字 + '='。"""
    return "".join(random.sample(ALNUM, max(1, length - 1))) + "="


def _secure_body(qs):
    """新版请求体：AES(SAFE_CODE_APP, qs+ts) 分段封装 + ts/rnd 字段。"""
    ts = int(time.time() * 1000)
    rnd = _rnd_str(16)
    b64 = aes_b64(SAFE_CODE_APP, str(qs) + str(ts))
    return (_f_str(1, rnd + b64[:4]) + _f_str(2, b64[4:])
            + _f_str(3, _rnd_str(20)) + _f_int(4, ts) + _f_str(5, rnd))


def _zone_params(udid):
    params = {
        "plat": "tv", "vOs": "16", "_vOsCode": "36", "vApp": APP_VC,
        "vName": APP_VNAME, "pkg": APP_PKG,
        "appName": "%E6%A9%98%E6%B1%81",
        "udid": udid, "uuid": udid, "chid": "10000",
        "androidID": udid, "net": "1", "young": 0, "tenantId": "*",
        "v": 1, "device": 0, "lang": "zh", "country": "CN",
        "cpu": "arm64-v8a",
    }
    return json.dumps(params, ensure_ascii=False, separators=(",", ":"))


def _app_params(udid, ts, rnd, sig, ao):
    params = {
        "country": "CN", "vName": APP_VNAME, "cpuId": "", "young": 0,
        "facturer": "OnePlus", "pkg": APP_PKG, "uuid": udid,
        "resolution": "1080x2256", "mac": "02%3A00%3A00%3A00%3A00",
        "sig": sig, "abid": "7470", "model": "PJX110", "plat": "tv",
        "udid": udid, "dpi": "480", "net": "1", "lang": "zh",
        "random_str": rnd, "brand": "OnePlus", "timestamp": ts,
        "density": "3.0", "appName": "%E6%A9%98%E6%B1%81",
        "cpu": "arm64-v8a", "chid": "10000", "carrier": "%E8%81%94%E9%80%9A",
        "sig2": ao[:8], "v": 1, "sig3": ao[8:], "tenantId": "*",
        "_vOsCode": "36", "vOs": "16", "vApp": APP_VC, "device": 0,
        "androidID": udid,
    }
    return json.dumps(params, ensure_ascii=False, separators=(",", ":"))


class Spider(BaseSpider):
    def __init__(self):
        self.host = DEFAULT_HOST
        self._ssl_ctx = None
        self._session = None
        self._blocked_until = 0.0     # EdgeOne 拦截冷却截止时间
        self._line_cache = {}         # vid -> {"order": [source...], "map": {source: [path...]}}
        self._token_val = ""          # 新版协议登录 token
        self._rsa1 = (int(RSA1_N, 16), RSA1_E)
        self._rsa2 = None             # /api/v5/find/app/zone 下发的二级 RSA 公钥
        self._auth_host = ""
        self._auth_tried = 0.0
        self._udid = hashlib.md5(("%s%s" % (time.time(), os.getpid())).encode()).hexdigest()[:16].upper()
        if requests is not None:
            try:
                s = requests.Session()
                s.trust_env = False
                self._session = s
            except Exception:
                self._session = None

    # ------------------------------------------------------------------ 基础

    def getName(self):
        return "橘汁"

    def init(self, extend=""):
        ext = _t(extend)
        if ext.startswith("http"):
            self.host = ext.rstrip("/")
        elif ext.startswith("{"):
            try:
                cfg = json.loads(ext)
                if isinstance(cfg, dict) and _t(cfg.get("host")):
                    self.host = _t(cfg.get("host")).rstrip("/")
            except Exception:
                pass
        if getattr(self, "_auth_host", "") != getattr(self, "host", ""):
            self._rsa2 = None
            self._token_val = ""
        return None

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return [200, "text/plain", ""]

    def destroy(self):
        sess = getattr(self, "_session", None)
        if sess is not None:
            try:
                sess.close()
            except Exception:
                pass
            self._session = None

    def _ctx(self):
        if self._ssl_ctx is None:
            try:
                self._ssl_ctx = ssl.create_default_context()
            except Exception:
                self._ssl_ctx = ssl._create_unverified_context()
        return self._ssl_ctx

    # ---------------- gdsaj 新版协议握手（2026-12-26） ----------------
    def _http_raw(self, url, data=None, headers=None, timeout=15):
        req = urllib.request.Request(url, data=data, headers=headers or {},
                                     method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx()) as resp:
                return resp.getcode(), resp.read()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read()
            except Exception:
                return exc.code, b""
        except Exception:
            return 0, b""

    def _login(self, base):
        body = json.dumps({
            "username": "tv_%s" % self._udid[:10].lower(),
            "password": hashlib.md5(("tv" + self._udid).encode()).hexdigest(),
            "udid": self._udid,
        }).encode("utf-8")
        h = {"User-Agent": "okhttp/3.12.1", "Content-Type": "application/json"}
        self._http_raw(base + "/api/ex/v3/user/register", body, h)
        code, data = self._http_raw(base + "/api/ex/v3/user/login", body, h)
        if code == 200 and data:
            try:
                d = json.loads(data.decode("utf-8", "replace")).get("data") or {}
                self._token_val = _t(d.get("token") or (d.get("user") or {}).get("token") or "")
            except Exception:
                self._token_val = ""

    def _zone(self, base):
        ts = int(time.time() * 1000)
        rnd = _rnd_str(16)
        sign = _rsa_pkcs1_b64(self._rsa1[0], self._rsa1[1], (str(ts) + rnd).encode("utf-8"))
        body = (_f_int(1, ts) + _f_str(2, sign) + _f_str(3, rnd)
                + _f_str(4, rnd) + _f_str(5, rnd))
        h = {"User-Agent": "okhttp/3.12.1", "Content-Type": "application/x-protobuf",
             "Accept": "application/x-protobuf", "Cache-Control": "no-cache",
             "publicParams": _zone_params(self._udid)}
        code, data = self._http_raw(base + "/api/v5/find/app/zone", body, h)
        if code != 200 or not data:
            raise ValueError("zone http %s" % code)
        top = pb_fields(data)
        der = ""
        for seg in (top.get(3) or []):
            if not isinstance(seg, (bytes, bytearray)):
                continue
            inner = pb_fields(bytes(seg))
            der = "".join(_str(inner, no) for no in (1, 2, 4, 5))
            break
        if not der:
            raise ValueError("zone no secondary key")
        self._rsa2 = _rsa_key_from_der(der)

    def _auth_ready(self):
        return self._rsa2 is not None and self._auth_host == self.host

    def _auth_ensure(self):
        if self._auth_ready():
            return True
        now = time.time()
        if self._auth_tried and now - self._auth_tried < 60:
            return False
        self._auth_tried = now
        base = self.host.rstrip("/")
        for _ in range(3):
            try:
                self._login(base)
                self._zone(base)
                if self._rsa2 is not None:
                    self._auth_host = self.host
                    return True
            except Exception:
                pass
            time.sleep(1.5)
        return False

    def _app_headers(self):
        ts = int(time.time() * 1000)
        rnd = _rnd_str(16)
        sig = _rsa_pkcs1_b64(self._rsa2[0], self._rsa2[1],
                             (str(ts) + rnd + APP_VC).encode("utf-8"))
        ao = aes_b64(SAFE_KEY, str(ts) + rnd)
        h = {"User-Agent": "okhttp/3.12.1", "Accept": "application/json",
             "Cache-Control": "no-cache",
             "publicParams": _app_params(self._udid, ts, rnd, sig, ao)}
        if self._token_val:
            h["token"] = self._token_val
        return h

    def _post(self, base, path, qs, body, timeout=12):
        headers = self._app_headers()
        headers["Content-Type"] = "application/x-protobuf"
        headers["Accept"] = "application/x-protobuf"
        url = base.rstrip("/") + path
        if self._session is not None:
            try:
                resp = self._session.post(url, data=body, headers=headers, timeout=timeout)
                return resp.status_code, resp.content
            except Exception:
                try:
                    resp = self._session.post(url, data=body, headers=headers,
                                              timeout=timeout, verify=False)
                    return resp.status_code, resp.content
                except Exception:
                    return 0, b""
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx()) as resp:
                return resp.getcode(), resp.read()
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read()
            except Exception:
                return exc.code, b""
        except Exception:
            try:
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    return resp.getcode(), resp.read()
            except urllib.error.HTTPError as exc:
                return exc.code, b""
            except Exception:
                return 0, b""

    def _call(self, path, params, raw_params=None, deadline=None):
        """新版协议：参数拼 query 串整体进加密请求体（不放 URL），先握手再发。"""
        if raw_params is not None:
            if isinstance(raw_params, str):
                qs = raw_params
            else:
                qs = "&".join("%s=%s" % (key, raw_params[key]) for key in raw_params)
        else:
            qs = "&".join("%s=%s" % (key, params[key]) for key in params)
        if not self._auth_ensure():
            return b""
        body = _secure_body(qs)
        hosts = [self.host] + [one for one in HOST_FALLBACKS if one != self.host]
        # 冷却期内：只打主域、超时压短。被 EdgeOne 拦的时候换 host 只会放大触发。
        cooling = self._blocked_until > time.time()
        if cooling:
            hosts = hosts[:1]
        for base in hosts:
            timeout = 3.0 if cooling else 12
            if deadline is not None:
                rem = deadline - time.monotonic()
                if rem <= 0.2:
                    break
                timeout = min(timeout, max(1.5, rem))
            code, payload = self._post(base, path, qs, body, timeout=timeout)
            if code == 200 and payload:
                self.host = base
                self._blocked_until = 0.0
                return payload
            if _is_block_page(code, payload):
                self._blocked_until = time.time() + BLOCK_COOLDOWN
                time.sleep(BLOCK_RETRY_DELAY)
                tl = min(timeout, 6.0)
                code, payload = self._post(base, path, qs, body, timeout=tl)
                if code == 200 and payload and not _is_block_page(code, payload):
                    self._blocked_until = 0.0
                    self.host = base
                    return payload
                break
        return b""

    @staticmethod
    def _unwrap(body):
        if not body:
            return {"error": "接口没有返回内容"}
        if body.lstrip()[:1] == b"{":
            try:
                data = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                return {"error": "接口返回的数据无法解析"}
            return {"error": _t(data.get("message") or data.get("msg") or "接口报错")}
        fields = pb_fields(body)
        code = _int(fields, 1, -1)
        if code != 200:
            return {"error": _str(fields, 2) or ("请求失败(%s)" % code)}
        return {"data": _first(fields, 3) or b""}

    def _api(self, path, params, kind, deadline=None):
        """kind: list / detail / url。返回统一结构。"""
        payload = self._call(path, params, deadline=deadline)
        result = self._unwrap(payload)
        if "error" in result:
            return result
        data = result.get("data") or b""
        if not data:
            return {"error": "接口没有返回数据"}
        if kind == "list":
            fields = pb_fields(data)
            return {"items": [pb_fields(seg) for seg in fields.get(1, [])]}
        return {"fields": pb_fields(data)}

    # ------------------------------------------------------------------ 列表

    @staticmethod
    def _video(fields):
        vid = _int(fields, 3)
        name = _str(fields, 5)
        if not vid or not name:
            return None
        return {
            "vod_id": str(vid),
            "vod_name": name,
            "vod_pic": _cover(_first(fields, 2)),
            "vod_remarks": _str(fields, 13),
            "vod_year": _str(fields, 14),
            "vod_area": _str(fields, 1),
            "vod_actor": _str(fields, 12),
            "vod_director": _str(fields, 7),
            "vod_content": _strip(_str(fields, 4)),
        }

    def _video_list(self, raw):
        out = []
        for fields in raw:
            item = self._video(fields)
            if item:
                out.append(item)
        return out

    # ---------------- 无播放源条目过滤（2026-12-16，#202）----------------
    # 症状：搜索/分类里部分「小说推文封面」海报点不进、弹回搜索页。根因不是触摸/布局，
    # 而是这些条目的 getDetail 只回一条占位段（f2=暂无播放源 / f9=未知源 / f4 空），
    # detailContent 按「无 path」过滤后返回空列表 → 壳拿不到详情就退回。
    # 抽样 37 条：封面含 /novel-pic/ 的 5 条里 4 条无源，其余 32 条全正常；
    # 但「婚礼审判进行时」也是 novel-pic 却可播 → 不能按封面域名一刀切，必须探一次详情。
    _NOVEL_MARK = "/novel-pic/"
    _PROBE_CACHE = {}       # vid -> (ts, ok)，会话内缓存，避免翻页/重复搜索反复打详情接口
    _PROBE_TTL = 600
    _PROBE_TIMEOUT = 3.0

    def _novel_has_source(self, vid):
        """轻量探 getDetail：field29 里 f4 非空才算有播放源。探测失败一律保留，不误杀。"""
        vid = _t(vid)
        if not vid:
            return True
        hit = self._PROBE_CACHE.get(vid)
        if hit and time.time() - hit[0] < self._PROBE_TTL:
            return hit[1]
        ok = True
        try:
            deadline = time.monotonic() + self._PROBE_TIMEOUT
            result = self._api("/api/proto/v5/drama/getDetail", {"id": vid}, "detail",
                               deadline=deadline)
            segs = (result.get("fields") or {}).get(29) or []
            # 只有「明确拿到占位段且 f4 全空」才判无源；接口报错/空返回一律保留，
            # 否则一次 429/超时就会把正常海报全删掉。
            ok = any(bool(_str(pb_fields(seg), 4)) for seg in segs) if segs else True
        except Exception:
            ok = True
        try:
            self._PROBE_CACHE[vid] = (time.time(), ok)
            if len(self._PROBE_CACHE) > 256:
                now = time.time()
                for key in [k for k, v in self._PROBE_CACHE.items()
                            if now - v[0] > self._PROBE_TTL]:
                    self._PROBE_CACHE.pop(key, None)
                if len(self._PROBE_CACHE) > 256:
                    self._PROBE_CACHE.clear()
        except Exception:
            pass
        return ok

    def _drop_no_source(self, items):
        """列表层过滤：只剔除 novel-pic 封面且详情无播放源的条目；其余原样返回。"""
        if not items:
            return items
        suspects = [(i, it) for i, it in enumerate(items)
                    if self._NOVEL_MARK in _t(it.get("vod_pic"))]
        if not suspects:
            return items
        flags = [True] * len(suspects)
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [pool.submit(self._novel_has_source, it.get("vod_id"))
                        for _, it in suspects]
                for i, fut in enumerate(futs):
                    try:
                        flags[i] = bool(fut.result(timeout=5))
                    except Exception:
                        flags[i] = True
        except Exception:
            for i, (_, it) in enumerate(suspects):
                flags[i] = self._novel_has_source(it.get("vod_id"))
        drop = set(suspects[i][0] for i, ok in enumerate(flags) if not ok)
        return [it for i, it in enumerate(items) if i not in drop] if drop else items

    # ================= 九项 tab 筛选（2026-12-03 从 gdsaj 旧版迁回） =================
    # 筛选项：GET /api/ex/v3/drama/typeExtend?cate=<typeId1>，明文 JSON，只要 UA。
    # 请求参数名是 APK 管理端 Java 字段名 vodXxx，不是 JSON 字段名（movieClass 等）。
    # 实测（2026-12-03，juziappcc 新域名）：typeExtend 九项齐全；protobuf 分类接口
    # 的 URL query 仍认 vodClass/vodYear/vodOrderBy，筛选与翻页都生效。
    # 2026-12-03 实测：vodState/vodVersion 虽在 typeExtend 出现，但服务端忽略
    # （正片/预告片/花絮、高清版/剧场版… 结果完全一致），保留仅为与站点九项对齐。
    # 其余七项（分类/地区/年份/语言/排序/演员/导演）均实测生效。
    _FILTER_MAP = (('movieClass', 'vodClass', '分类'),
                   ('area', 'vodArea', '地区'),
                   ('year', 'vodYear', '年份'),
                   ('lang', 'vodLang', '语言'),
                   ('extendSort', 'vodOrderBy', '排序'),
                   ('star', 'vodActor', '演员'),
                   ('director', 'vodDirector', '导演'),
                   ('state', 'vodState', '状态'),
                   ('version', 'vodVersion', '版本'))
    _ft_cache = {}   # typeId -> (ts, filters)，成功缓存 6h，失败不写缓存

    def _get_json(self, url, timeout=6):
        headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'}
        if self._session is not None:
            try:
                resp = self._session.get(url, headers=headers, timeout=timeout, verify=False)
                return resp.text
            except Exception:
                pass
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx()) as resp:
                return resp.read().decode('utf-8', 'replace')
        except Exception:
            return ''

    def _filters(self, tid):
        """取某个顶层分类的九项筛选（成功缓存 6 小时）"""
        hit = self._ft_cache.get(tid)
        if hit and time.time() - hit[0] < 21600:
            return hit[1]
        out = []
        try:
            text = self._get_json(self.host + '/api/ex/v3/drama/typeExtend?cate=%s' % tid)
            data = (json.loads(text).get('data') or {}) if text else {}
            for src, dst, label in self._FILTER_MAP:
                vals = []
                for value in str(data.get(src) or '').split(','):
                    value = value.strip()
                    if value and value not in vals:
                        vals.append(value)
                if not vals:
                    continue
                if dst == 'vodOrderBy':
                    opts = [{'n': v, 'v': v} for v in vals]
                else:
                    opts = [{'n': '全部', 'v': ''}] + [{'n': v, 'v': v} for v in vals]
                out.append({'key': dst, 'name': label, 'value': opts})
        except Exception:
            out = []
        if out:
            self._ft_cache[tid] = (time.time(), out)
        return out

    def homeContent(self, filter=True):
        cats = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        if not filter:
            return {"class": cats}
        filters = {}
        tids = [c['type_id'] for c in cats if c['type_id'] != 'home']
        bag = {}
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=7) as pool:
                futs = {pool.submit(self._filters, tid): tid for tid in tids}
                for fut, tid in futs.items():
                    try:
                        bag[tid] = fut.result(timeout=8)
                    except Exception:
                        bag[tid] = []
        except Exception:
            for tid in tids:
                bag[tid] = self._filters(tid)
        for tid in tids:
            if bag.get(tid):
                filters[tid] = bag[tid]
        return {"class": cats, "filters": filters}

    def homeVideoContent(self):
        result = self._api("/api/proto/v5/drama/search",
                           {"page": "1", "pagesize": "20"}, "list")
        raw = self._video_list(result.get("items") or [])
        return {"list": self._drop_no_source(raw)}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        if not tid or tid == "home":
            items = self.homeVideoContent().get("list") or []
            return {"list": items, "page": page, "pagecount": 1,
                    "limit": len(items), "total": len(items)}
        params = {"typeId1": tid, "page": str(page), "pagesize": "20"}
        # extend 是 dict；兼容调用方传 JSON 字符串。只收九项 vodXxx，避免把无关键塞进签名。
        try:
            ext = extend or {}
            if isinstance(ext, str) and ext.strip().startswith('{'):
                ext = json.loads(ext)
            if isinstance(ext, dict):
                valid = set(dst for _src, dst, _label in self._FILTER_MAP)
                for key in valid:
                    value = ext.get(key)
                    if value is None:
                        continue
                    value = str(value).strip()
                    if value and value not in ('全部', '*'):
                        params[key] = value
        except Exception:
            pass
        result = self._api("/api/proto/v5/drama/category", params, "list")
        raw_items = self._video_list(result.get("items") or [])
        items = self._drop_no_source(raw_items)
        more = len(raw_items) >= 20      # 翻页按站点原始条数，别被过滤后的数量提前截断
        return {
            "list": items,
            "page": page,
            "pagecount": page + 1 if more else page,
            "limit": len(items),
            "total": page * 20 if more else (page - 1) * 20 + len(raw_items),
        }

    def searchContent(self, key, quick=False, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        result = self._api("/api/proto/v5/drama/search",
                           {"page": str(page), "pagesize": "20", "searchKeys": _t(key)}, "list")
        raw_items = self._video_list(result.get("items") or [])
        items = self._drop_no_source(raw_items)
        more = len(raw_items) >= 20      # 翻页按站点原始条数，别被过滤后的数量提前截断
        return {"list": items, "page": page,
                "pagecount": page + 1 if more else page,
                "limit": len(items),
                "total": page * 20 if more else (page - 1) * 20 + len(raw_items)}

    def searchContentPage(self, key, quick, pg="1"):
        return self.searchContent(key, quick, pg)

    # ------------------------------------------------------------------ 详情

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid = _t(vid)
        if not vid:
            return {"list": []}
        result = self._api("/api/proto/v5/drama/getDetail", {"id": vid}, "detail")
        fields = result.get("fields") or {}
        videos = fields.get(29) or []
        if not videos:
            return {"list": []}

        groups = {}
        order = []
        for seg in videos:
            vf = pb_fields(seg)
            source = _str(vf, 9) or _str(vf, 11) or "default"
            path = _str(vf, 4)
            if not path:
                continue
            if source not in groups:
                groups[source] = {"name": _str(vf, 10) or source, "eps": []}
                order.append(source)
            ep = _int(vf, 13)
            name = _str(vf, 2)
            if not name or name.isdigit():
                name = ("第%d集" % ep) if ep > 0 else "正片"
            groups[source]["eps"].append({
                "name": name,
                "s": source,
                "p": path,
            })

        play_from = []
        play_url = []
        line_map = {}
        for source in order:
            group = groups[source]
            if not group["eps"]:
                continue
            label = group["name"] or source
            if label in play_from:
                label = "%s-%d" % (label, len(play_from))
            entries = []
            for ep in group["eps"]:
                # v=vid：令牌线（JD- 等）取不到直链时，靠它在同集的其他线路里找可播地址
                entries.append("%s$%s" % (ep["name"],
                                          _b64e({"s": source, "p": ep["p"], "v": vid})))
            play_from.append(label)
            play_url.append("#".join(entries))
            line_map[source] = [ep["p"] for ep in group["eps"]]

        if not play_from:
            return {"list": []}

        # 线路表缓存（播放时兄弟线回退用）：只留最近 8 部，避免长会话涨内存
        try:
            self._line_cache[vid] = {"order": list(line_map.keys()), "map": line_map}
            while len(self._line_cache) > 8:
                self._line_cache.pop(next(iter(self._line_cache)))
        except Exception:
            pass

        item = {
            "vod_id": vid,
            "vod_name": _str(fields, 9),
            "vod_pic": _cover(_first(fields, 2)),
            "vod_remarks": _str(fields, 26),
            "vod_year": _str(fields, 18),
            "vod_area": _str(fields, 1),
            "vod_actor": _str(fields, 25),
            "vod_director": _str(fields, 12),
            "vod_content": _strip(_str(fields, 6)),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [item]}

    # ------------------------------------------------------------------ 播放

    def playerContent(self, flag, id, vipFlags=None):
        deadline = time.monotonic() + 12.0
        header = {"User-Agent": "okhttp/3.12.1"}
        fail = {"parse": 0, "url": "", "header": header}
        raw_id = _t(id)
        if "$" in raw_id:
            raw_id = raw_id.split("$", 1)[-1].strip()
        try:
            payload = _b64d(raw_id)
        except Exception:
            return fail
        source = _t(payload.get("s"))
        path = _t(payload.get("p"))
        if not source or not path:
            return fail

        url = self._usable_url(source, path, deadline)
        if url:
            return {"parse": 0, "url": url, "header": header}

        # 令牌线（JD4K-可下载 等）：站点只回 `JD-xxxx` 播放令牌，直链在 APP 私有播放器里，
        # videoUsableUrl 原样回令牌 → TVBox 拿不到流。这里退到「同一集的兄弟线路」，
        # 用户在列表里点这条线仍能看（换源，不是黑屏）。（#190）
        alt = self._sibling_url(_t(payload.get("v")), source, path, deadline)
        if alt:
            return {"parse": 0, "url": alt, "header": header}
        return fail

    def _usable_url(self, source, path, deadline=None):
        """调 videoUsableUrl 换直链；令牌/空/非 http 一律返回 ""。"""
        params = {"vodPlayFrom": source, "playUrl": urllib.parse.quote(path, safe="")}
        result = self._api("/api/proto/v5/videoUsableUrl", params, "url", deadline=deadline)
        if "error" in result:
            return ""
        url = _str(result.get("fields") or {}, 1)
        if not url.startswith("http"):
            return ""
        return url

    def _sibling_url(self, vid, source, path, deadline=None):
        """同剧同集的兄弟线路回退：最多试 2 条，跳过令牌线与自身。"""
        if not vid:
            return ""
        ent = self._line_cache.get(vid)
        if not ent:
            return ""
        paths = ent["map"].get(source) or []
        idx = 0
        if path in paths:
            idx = paths.index(path)
        tried = 0
        for other in ent["order"]:
            if other == source or tried >= 2:
                continue
            cand = ent["map"].get(other) or []
            if not cand:
                continue
            cand_path = cand[idx] if idx < len(cand) else cand[0]
            if cand_path == path or _is_token_path(cand_path):
                continue
            tried += 1
            if deadline is not None and deadline - time.monotonic() < 1.0:
                break
            url = self._usable_url(other, cand_path, deadline)
            if url:
                return url
        return ""


def _b64e(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return "zj:" + base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")


def _b64d(text):
    raw = text[3:] if text.startswith("zj:") else text
    raw += "=" * (-len(raw) % 4)
    return json.loads(base64.urlsafe_b64decode(raw.encode("utf-8")).decode("utf-8"))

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

