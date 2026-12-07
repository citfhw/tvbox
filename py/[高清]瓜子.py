# coding = utf-8
#!/usr/bin/python
import re
import sys
import json
import html
import time
import base64
import hashlib
import random
import string
import urllib.parse
# ---------------------------------------------------------------------------
# 加解密依赖（2026-12-04 修复「线路取流播放失败」）：
#   原实现顶部硬 `from Crypto... import ...`。实测（无 pycryptodome 的 Python
#   环境，与指南 §依赖 pycryptodome 的说明一致）会直接 ImportError —— 整个源加载
#   失败，首页/搜索/详情/取流全部为空，表现为「取流播放失败」。
#   现改为：有 pycryptodome 走原路径，没有则回退纯标准库实现
#   （AES-128-CBC + RSA PKCS1v1.5，vendored 自 12.3 参考版 `瓜子.py`），
#   保证任何 Python 环境都能跑，不再强制第三方依赖。
try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad, unpad
    from Crypto.PublicKey import RSA
    from Crypto.Cipher import PKCS1_v1_5
    _HAS_CRYPTO = True
except Exception:
    AES = None
    RSA = None
    PKCS1_v1_5 = None
    _HAS_CRYPTO = False

    def pad(data, block_size=16):          # PKCS7 填充（纯标准库回退）
        n = block_size - (len(data) % block_size)
        return data + bytes([n]) * n

    def unpad(data, block_size=16):        # PKCS7 去填充
        if not data:
            return data
        n = data[-1]
        if n < 1 or n > block_size or len(data) < n:
            return data
        return data[:-n]

    # ---------------- 纯标准库 AES-128-CBC（vendored：12.3 参考版瓜子.py） ----
    _SBOX_HEX = (
        '637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0'
        'b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275'
        '09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf'
        'd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2'
        'cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb'
        'e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08'
        'ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e'
        'e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16'
    )
    _SBOX = bytes.fromhex(_SBOX_HEX)
    _INV_SBOX = bytearray(256)
    for _i, _v in enumerate(_SBOX):
        _INV_SBOX[_v] = _i
    _INV_SBOX = bytes(_INV_SBOX)
    _RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]

    def _xtime(a):
        a <<= 1
        if a & 0x100:
            a = (a ^ 0x1b) & 0xff
        return a

    def _mul(a, b):
        r = 0
        while b:
            if b & 1:
                r ^= a
            a = _xtime(a)
            b >>= 1
        return r

    def _expand_key(key):
        nk = len(key) // 4
        nr = nk + 6
        w = [[key[4 * i], key[4 * i + 1], key[4 * i + 2], key[4 * i + 3]] for i in range(nk)]
        for i in range(nk, 4 * (nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [_SBOX[b] for b in t]
                t[0] ^= _RCON[i // nk - 1]
            elif nk > 6 and i % nk == 4:
                t = [_SBOX[b] for b in t]
            w.append([w[i - nk][j] ^ t[j] for j in range(4)])
        return w, nr

    def _add_round_key(s, w, rnd):
        for c in range(4):
            k = w[rnd * 4 + c]
            for r in range(4):
                s[r][c] ^= k[r]

    def _encrypt_block(block, w, nr):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        _add_round_key(s, w, 0)
        for rnd in range(1, nr + 1):
            for r in range(4):
                for c in range(4):
                    s[r][c] = _SBOX[s[r][c]]
            for r in range(1, 4):
                s[r] = s[r][r:] + s[r][:r]
            if rnd != nr:
                for c in range(4):
                    a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                    s[0][c] = _mul(a0, 2) ^ _mul(a1, 3) ^ a2 ^ a3
                    s[1][c] = a0 ^ _mul(a1, 2) ^ _mul(a2, 3) ^ a3
                    s[2][c] = a0 ^ a1 ^ _mul(a2, 2) ^ _mul(a3, 3)
                    s[3][c] = _mul(a0, 3) ^ a1 ^ a2 ^ _mul(a3, 2)
            _add_round_key(s, w, rnd)
        return bytes(s[r][c] for c in range(4) for r in range(4))

    def _decrypt_block(block, w, nr):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        _add_round_key(s, w, nr)
        for rnd in range(nr - 1, -1, -1):
            for r in range(1, 4):
                s[r] = s[r][-r:] + s[r][:-r]
            for r in range(4):
                for c in range(4):
                    s[r][c] = _INV_SBOX[s[r][c]]
            _add_round_key(s, w, rnd)
            if rnd != 0:
                for c in range(4):
                    a0, a1, a2, a3 = s[0][c], s[1][c], s[2][c], s[3][c]
                    s[0][c] = _mul(a0, 14) ^ _mul(a1, 11) ^ _mul(a2, 13) ^ _mul(a3, 9)
                    s[1][c] = _mul(a0, 9) ^ _mul(a1, 14) ^ _mul(a2, 11) ^ _mul(a3, 13)
                    s[2][c] = _mul(a0, 13) ^ _mul(a1, 9) ^ _mul(a2, 14) ^ _mul(a3, 11)
                    s[3][c] = _mul(a0, 11) ^ _mul(a1, 13) ^ _mul(a2, 9) ^ _mul(a3, 14)
        return bytes(s[r][c] for c in range(4) for r in range(4))

    def _pp_aes_encrypt(raw, key, iv):
        w, nr = _expand_key(key)
        data = pad(raw, 16)
        out = b''
        prev = iv
        for i in range(0, len(data), 16):
            blk = bytes(x ^ y for x, y in zip(data[i:i + 16], prev))
            prev = _encrypt_block(blk, w, nr)
            out += prev
        return out

    def _pp_aes_decrypt(raw, key, iv):
        w, nr = _expand_key(key)
        out = b''
        prev = iv
        for i in range(0, len(raw) - len(raw) % 16, 16):
            blk = raw[i:i + 16]
            dec = _decrypt_block(blk, w, nr)
            out += bytes(x ^ y for x, y in zip(dec, prev))
            prev = blk
        return unpad(out, 16)

    # ---------------- 纯标准库 RSA PKCS1 v1.5（vendored） ----------------
    def _der_read(b, i):
        tag = b[i]
        i += 1
        ln = b[i]
        i += 1
        if ln & 0x80:
            n = ln & 0x7f
            ln = int.from_bytes(b[i:i + n], 'big')
            i += n
        return tag, b[i:i + ln], i + ln

    def _pem_body(pem):
        out = []
        for line in pem.strip().splitlines():
            line = line.strip()
            if not line or line.startswith('-----'):
                continue
            out.append(line)
        return base64.b64decode(''.join(out))

    def _parse_private(pem):
        der = _pem_body(pem)
        _, seq, _ = _der_read(der, 0)
        i = 0
        _, _ver, i = _der_read(seq, i)
        tag2, _v2, i2 = _der_read(seq, i)
        if tag2 == 0x02:
            pkcs1 = seq
        else:
            _, octets, i = _der_read(seq, i2)
            _, pkcs1, _ = _der_read(octets, 0)
        j = 0
        _, _v, j = _der_read(pkcs1, j)
        _, n, j = _der_read(pkcs1, j)
        _, e, j = _der_read(pkcs1, j)
        _, d, j = _der_read(pkcs1, j)
        return int.from_bytes(n, 'big'), int.from_bytes(e, 'big'), int.from_bytes(d, 'big')

    def _parse_public(pem):
        der = _pem_body(pem)
        _, spki, _ = _der_read(der, 0)
        i = 0
        _, _alg, i = _der_read(spki, i)
        _, bits, i = _der_read(spki, i)
        if bits and bits[0] == 0:
            bits = bits[1:]
        _, rs, _ = _der_read(bits, 0)
        j = 0
        _, n, j = _der_read(rs, j)
        _, e, j = _der_read(rs, j)
        return int.from_bytes(n, 'big'), int.from_bytes(e, 'big')

    def _pp_rsa_encrypt_b64(msg, pub_pem):
        n, e = _parse_public(pub_pem)
        k = (n.bit_length() + 7) // 8
        ps = bytearray()
        while len(ps) < k - 3 - len(msg):
            ps.append(random.randint(1, 255))
        eb = b'\x00\x02' + bytes(ps) + b'\x00' + msg
        return base64.b64encode(pow(int.from_bytes(eb, 'big'), e, n).to_bytes(k, 'big')).decode()

    def _pp_rsa_decrypt_b64(s, priv_pem):
        n, _e, d = _parse_private(priv_pem)
        k = (n.bit_length() + 7) // 8
        c = base64.b64decode(s)
        em = pow(int.from_bytes(c, 'big'), d, n).to_bytes(k, 'big')
        if len(em) < 2 or em[0] != 0 or em[1] != 2:
            raise ValueError('RSA 解密填充异常')
        idx = em.find(b'\x00', 2)
        if idx < 0:
            raise ValueError('RSA 解密填充异常')
        return em[idx + 1:]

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

sys.path.append('..')

# ============================================================================
# 封面 URL 归一化（2026-11-10 修复"部分图标显示异常"）
#   全站封面都在 images.67c6c7a.com 一个图床：149 条抽样中 83 条是 WebP(56%)、
#   64 条是真 JPEG。WebP 那批在部分 TVBox/盒子渲染器上不出图 —— 正好对应
#   "部分图标异常"（不是全部）。该图床不支持 x-oss-process 转码参数，
#   只能经 wsrv.nl 转 jpg（实测 200 image/jpeg）。
#   另有少量 vod_pic 只给了域名（"https://images.67c6c7a.com/"），
#   请求恒 403，直接置空交给壳显示占位图，别发这个必败请求。
# ============================================================================
def _pic_host(u):
    m = re.match(r'^https?://([^/]+)', str(u or ''), re.I)
    return m.group(1).lower() if m else ''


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
        return ''                            # 只有域名，必然 403
    low = u.lower()
    if 'wsrv.nl/?' in low or 'wesrv.nl/?' in low or 'x-oss-process=' in low:
        return u
    if '.webp' not in low and 'fmt=webp' not in low:
        return u
    return 'https://wsrv.nl/?url=' + urllib.parse.quote(re.sub(r'^https?://', '', u), safe='') + '&output=jpg'


class Spider(Spider):
    def __init__(self):
        self.name = "瓜子"
        self.hosts = [
            # 2026-12-04 实战对齐：模拟器饭太硬线路 Jar 源（csp_WexAiGuaZiGuard）当前
            # 实际使用的 API 域名（从本地代理 dnsPic 参数 referer= 抓到）。旧池保留做 failover。
            'https://sdapi.m5rwgtj.com',
            'https://apinew.uozvr.com',
            'https://api.w32z7vtd.com',
            'https://api.6a7nnf7.com',
            'https://api.umygrx3.com',
            'https://api.rmedphk.com'
        ]
        self.host_index = 0
        self.host = self.hosts[self.host_index]

        # AES 固定密钥（与Java版一致）
        self.AES_KEY = 'OITxa5OqAYjhswxx'
        self.AES_IV = 'rCMNwZASNBKZ8mXV'

        # RSA 公钥/私钥
        self.RSA_PUBLIC_KEY = "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDUM5+/y8sPsWkd1/RQS64X259EUwxFXFE5HlA65MqrxnPs0JqoSRojSDy5QhwvROlaD6TwRQHKMY2OAZ6SnQeUJsChTEFIR9qUkwrs3/MVUMxjsv6JS6Oe/juclyJGTgVmDhB55EafXsD0SQYVj/QXXsxR6ewR5E2kL52yAAD4yQIDAQAB"
        self.RSA_PRIVATE_KEY = """-----BEGIN RSA PRIVATE KEY-----
MIICdgIBADANBgkqhkiG9w0BAQEFAASCAmAwggJcAgEAAoGAe6hKrWLi1zQmjTT1
ozbE4QdFeJGNxubxld6GrFGximxfMsMB6BpJhpcTouAqywAFppiKetUBBbXwYsYU
1wNr648XVmPmCMCy4rY8vdliFnbMUj086DU6Z+/oXBdWU3/b1G0DN3E9wULRSwcK
ZT3wj/cCI1vsCm3gj2R5SqkA9Y0CAwEAAQKBgAJH+4CxV0/zBVcLiBCHvSANm0l7
HetybTh/j2p0Y1sTXro4ALwAaCTUeqdBjWiLSo9lNwDHFyq8zX90+gNxa7c5EqcW
V9FmlVXr8VhfBzcZo1nXeNdXFT7tQ2yah/odtdcx+vRMSGJd1t/5k5bDd9wAvYdI
DblMAg+wiKKZ5KcdAkEA1cCakEN4NexkF5tHPRrR6XOY/XHfkqXxEhMqmNbB9U34
saTJnLWIHC8IXys6Qmzz30TtzCjuOqKRRy+FMM4TdwJBAJQZFPjsGC+RqcG5UvVM
iMPhnwe/bXEehShK86yJK/g/UiKrO87h3aEu5gcJqBygTq3BBBoH2md3pr/W+hUM
WBsCQQChfhTIrdDinKi6lRxrdBnn0Ohjg2cwuqK5zzU9p/N+S9x7Ck8wUI53DKm8
jUJE8WAG7WLj/oCOWEh+ic6NIwTdAkEAj0X8nhx6AXsgCYRql1klbqtVmL8+95KZ
K7PnLWG/IfjQUy3pPGoSaZ7fdquG8bq8oyf5+dzjE/oTXcByS+6XRQJAP/5ciy1b
L3NhUhsaOVy55MHXnPjdcTX0FaLi+ybXZIfIQ2P4rb19mVq1feMbCXhz+L1rG8oa
t5lYKfpe8k83ZA==
-----END RSA PRIVATE KEY-----"""

        self.DEVICE_OLD_KEY = "aLFBMWpxBrIDAD1Si/KVvm41"

        # 设备信息（随机生成）
        self.deviceId = str(864150060000000 + random.randint(0, 9999))
        self.deviceKey = ''.join(random.choices('0123456789ABCDEF', k=40))  # 20字节hex大写
        self.token = ""
        self.token_id = ""
        self.registered = False

        self.header = {
            'User-Agent': 'Lavf/57.83.100',
            'code': 'GZ0369',
            'deviceId': self.deviceId,
            'lang': 'zh_cn',
            'Cache-Control': 'no-cache',
            'Content-Type': 'application/x-www-form-urlencoded',
            'Version': '2604028',
            'PackageName': 'com.ae06aebdbb.y286327f5a.ofe849883320260517',
            'Ver': '3.0.3.2',
            'api-ver': '3.0.3.2',
            'Referer': self.host
        }

        self.cache = {}
        self.cache_timeout = 300

        # ★ token 懒加载(项目铁律: 构造/init 里绝不发网络请求——TVBox 启动会对每个源
        #   都跑一遍构造, 在这里注册设备会把整体启动拖到几十秒)。首次业务请求经
        #   get_data -> _send_encrypted_request -> ensure_token() 自动完成注册/刷新。

    def getName(self):
        return self.name

    def init(self, extend=''):
        pass

    # ---------- 设备注册与认证 ----------
    def init_token(self):
        """初始化token：注册设备 -> 刷新"""
        print("===== 初始化设备认证 =====")
        try:
            if not self.registered:
                self.sign_up()
            # 刷新获取最终token
            self.refresh_token()
        except Exception as e:
            print(f"初始化token失败: {e}")
            # 兜底使用原有硬编码（几乎没用）
            self.token = '024212ef0975c5306a1434e113a46463.bc77313e11a248558a6ca244ca980944ec3421fa480c50e0229ad91f1cb15aea582603202cd71796885c9e5163e500f1b72f737059aff1ddb8beea47c5a331d6760540345b7f88b2302a0e6e09589f9dcf3ff9175d8c905f990203f5fc04748008ea7a366571cbf5b09509a873dcfba3cf1d5590385f5f7ef6e01d1850974aa220eb5178c89e61c24411af9b9a19435e.06fde789ece48d9b33c5dc857e04e9b5838f08264d928b87237d3476c4484b46'

    def sign_up(self):
        """注册设备"""
        print("注册新设备...")
        params = {
            "new_key": self.deviceKey,
            "old_key": self.DEVICE_OLD_KEY,
            "phone_type": 1,
            "code": ""
        }
        result = self._auth_request('/App/Authentication/Device/signUp', params)
        self._apply_auth(result)
        self.registered = True

    def sign_in(self):
        """登录设备"""
        print("设备登录...")
        params = {
            "new_key": self.deviceKey,
            "old_key": self.DEVICE_OLD_KEY
        }
        result = self._auth_request('/App/Authentication/Device/signIn', params)
        self._apply_auth(result)

    def _apply_auth(self, result):
        """从认证响应中提取token"""
        new_token = result.get('token', '')
        if not new_token:
            raise Exception("认证失败，无token返回: {}".format(result))
        self.token = new_token
        new_token_id = result.get('app_user_id', '')
        if new_token_id:
            self.token_id = new_token_id
        print(f"获取token成功, token前缀: {self.token[:30]}...")

    def refresh_token(self):
        """刷新token"""
        print("刷新token...")
        result = self._auth_request('/App/Authentication/Authenticator/refresh', {})
        self._apply_auth(result)

    def _auth_request(self, path, params):
        """认证类请求（不需要ensure_token）"""
        return self._send_encrypted_request(params, path, is_auth=True)

    # ---------- 业务请求核心（修复加密与签名） ----------
    def ensure_token(self):
        """确保token有效，如未就绪则重新获取"""
        if not self.token or not self.token_id:
            if self.registered:
                self.sign_in()
            else:
                self.sign_up()
            self.refresh_token()

    def _send_encrypted_request(self, data, path, is_auth=False):
        """
        发送加密请求，返回解密后的字典
        :param data: 业务参数字典
        :param path: 请求路径
        :param is_auth: 是否为认证类请求（signUp/signIn/refresh），此时不使用ensure_token
        """
        try:
            if not is_auth:
                self.ensure_token()

            # 1. 将参数转为JSON并AES加密
            json_params = json.dumps(data)
            encrypted = self.aes_encrypt(json_params, self.AES_KEY, self.AES_IV)
            request_key = encrypted.upper()  # Java中是bytesToHex(encrypted).toUpperCase()

            # 2. 生成keys (RSA加密 iv/key JSON)
            key_json = json.dumps({"iv": self.AES_IV, "key": self.AES_KEY})
            keys = self.rsa_encrypt(key_json, self.RSA_PUBLIC_KEY)

            # 3. 生成签名
            t = str(int(time.time()))
            sign_str = f"token_id=,token={self.token},phone_type=1,request_key={request_key},app_id=1,time={t},keys={keys}*&zvdvdvddbfikkkumtmdwqppp?|4Y!s!2br"
            signature = self.get_md5(sign_str)  # 已改为大写

            # 4. 构建请求体
            body = {
                'token': self.token,
                'token_id': '',
                'phone_type': '1',
                'time': t,
                'phone_model': 'xiaomi-25031',  # 与Java版保持一致
                'keys': keys,
                'request_key': request_key,
                'signature': signature,
                'app_id': '1',
                'ad_version': '1'
            }

            # 5. 发送请求
            url = f"{self.host}{path}"
            response = self.post(url, headers=self.header, data=body, timeout=10)

            if response.status_code != 200:
                raise Exception(f"HTTP {response.status_code}")

            resp_json = response.json()
            # 检查业务code（若不为200可能token过期）
            if 'code' in resp_json and resp_json['code'] != 200:
                print(f"业务错误码: {resp_json['code']}, 信息: {resp_json}")
                # 如果不是认证请求，尝试重新获取token后重试一次（这里简单处理，外层get_data已有重试）
                raise Exception("业务错误")

            data_section = resp_json.get('data')
            if not data_section:
                raise Exception("响应缺少data字段")

            encrypted_response = data_section.get('response_key', '')
            encrypted_keys = data_section.get('keys', '')

            # 6. 解密响应
            decrypted_keys_json = self.rsa_decrypt(encrypted_keys, self.RSA_PRIVATE_KEY)
            key_info = json.loads(decrypted_keys_json)
            resp_key = key_info['key']
            resp_iv = key_info['iv']
            decrypted_data = self.aes_decrypt(encrypted_response, resp_key, resp_iv)
            return json.loads(decrypted_data)

        except Exception as e:
            print(f"请求失败 [{path}]: {e}")
            return None

    def get_data(self, data, path, use_cache=True):
        """带重试和域名轮询的数据获取（保持原框架）"""
        try:
            cache_key = f"{path}_{hash(str(data))}" if use_cache else None
            if use_cache and cache_key in self.cache:
                cached_data, timestamp = self.cache[cache_key]
                if time.time() - timestamp < self.cache_timeout:
                    return cached_data

            for attempt in range(3):
                tried = 0
                while tried < len(self.hosts):
                    self.host = self.hosts[self.host_index]
                    self.header['Referer'] = self.host
                    result = self._send_encrypted_request(data, path)
                    if result is not None:
                        print(f"请求成功: {path}, 域名: {self.host}")
                        if use_cache and cache_key:
                            self.cache[cache_key] = (result, time.time())
                        return result

                    # 切换到下一个域名
                    self.host_index = (self.host_index + 1) % len(self.hosts)
                    tried += 1

                # 所有域名失败，尝试重新认证并重试
                if attempt < 2:
                    print("所有域名失败，尝试重新认证...")
                    try:
                        self.ensure_token()
                    except:
                        pass
                    self.host_index = 0
                else:
                    break
            return None
        except Exception as e:
            print(f"get_data异常: {e}")
            return None

    # ---------- 加解密工具 ----------
    def aes_encrypt(self, text, key, iv):
        try:
            if _HAS_CRYPTO:
                key_bytes = key.encode('utf-8')
                iv_bytes = iv.encode('utf-8')
                cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
                encrypted = cipher.encrypt(pad(text.encode('utf-8'), AES.block_size))
                return encrypted.hex().upper()
            return _pp_aes_encrypt(text.encode('utf-8'), key.encode('utf-8'), iv.encode('utf-8')).hex().upper()
        except Exception as e:
            print(f"AES加密失败: {e}")
            return ""

    def aes_decrypt(self, text, key, iv):
        try:
            if _HAS_CRYPTO:
                key_bytes = key.encode('utf-8')
                iv_bytes = iv.encode('utf-8')
                cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
                encrypted_bytes = bytes.fromhex(text)
                decrypted = unpad(cipher.decrypt(encrypted_bytes), AES.block_size)
                return decrypted.decode('utf-8')
            return _pp_aes_decrypt(bytes.fromhex(text), key.encode('utf-8'), iv.encode('utf-8')).decode('utf-8')
        except Exception as e:
            print(f"AES解密失败: {e}")
            return ""

    def rsa_encrypt(self, text, public_key_str):
        """RSA公钥加密（PKCS1v1.5）"""
        try:
            if _HAS_CRYPTO:
                key = RSA.import_key("-----BEGIN PUBLIC KEY-----\n" + public_key_str + "\n-----END PUBLIC KEY-----")
                cipher = PKCS1_v1_5.new(key)
                encrypted = cipher.encrypt(text.encode('utf-8'))
                return base64.b64encode(encrypted).decode('utf-8')
            pem = "-----BEGIN PUBLIC KEY-----\n" + public_key_str + "\n-----END PUBLIC KEY-----"
            return _pp_rsa_encrypt_b64(text.encode('utf-8'), pem)
        except Exception as e:
            print(f"RSA加密失败: {e}")
            return ""

    def rsa_decrypt(self, encrypted_data, private_key_str):
        """RSA私钥解密"""
        try:
            if _HAS_CRYPTO:
                encrypted_bytes = base64.b64decode(encrypted_data)
                rsa_key = RSA.import_key(private_key_str)
                cipher = PKCS1_v1_5.new(rsa_key)
                decrypted = cipher.decrypt(encrypted_bytes, None)
                return decrypted.decode('utf-8') if decrypted else ""
            return _pp_rsa_decrypt_b64(encrypted_data, private_key_str).decode('utf-8')
        except Exception as e:
            print(f"RSA解密失败: {e}")
            return ""

    def get_md5(self, text):
        return hashlib.md5(text.encode()).hexdigest().upper()  # 与Java一致大写

    # ---------- 业务方法（不变） ----------
    def homeContent(self, filter):
        result = {}
        classes = [
            {"type_name": "电影", "type_id": "1"},
            {"type_name": "电视剧", "type_id": "2"},
            {"type_name": "动漫", "type_id": "4"},
            {"type_name": "综艺", "type_id": "3"},
            {"type_name": "短剧", "type_id": "64"}
        ]
        result['class'] = classes
        filters = {}
        for cate in classes:
            tid = cate['type_id']
            filters[tid] = [
                {"key": "area", "name": "地区", "value": [
                    {"n": "全部", "v": "0"}, {"n": "大陆", "v": "大陆"}, {"n": "香港", "v": "香港"},
                    {"n": "台湾", "v": "台湾"}, {"n": "美国", "v": "美国"}, {"n": "韩国", "v": "韩国"},
                    {"n": "日本", "v": "日本"}, {"n": "英国", "v": "英国"}, {"n": "法国", "v": "法国"},
                    {"n": "泰国", "v": "泰国"}, {"n": "印度", "v": "印度"}, {"n": "其他", "v": "其他"}
                ]},
                {"key": "year", "name": "年份", "value": [
                    {"n": "全部", "v": "0"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"},
                    {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"},
                    {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"},
                    {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"},
                    {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"}, {"n": "2012", "v": "2012"},
                    {"n": "2011", "v": "2011"}, {"n": "2010", "v": "2010"}, {"n": "2009", "v": "2009"},
                    {"n": "2008", "v": "2008"}, {"n": "2007", "v": "2007"}, {"n": "2006", "v": "2006"},
                    {"n": "2005", "v": "2005"}, {"n": "更早", "v": "2004"}
                ]},
                {"key": "sort", "name": "排序", "value": [
                    {"n": "最新", "v": "d_id"}, {"n": "最热", "v": "d_hits"}, {"n": "推荐", "v": "d_score"}
                ]}
            ]
        result['filters'] = filters
        return result

    # 限制级分类（d_type），首页推荐里剔除
    HOME_BLOCK_TYPES = ('74', '75')

    def _fmt_remarks(self, vod_continu):
        """统一生成角标。注意：综艺等类的 vod_continu 是日期型（如 261022 = 26/10/22），
        直接拼「更新至261022集」会显示错乱，这里单独识别。"""
        try:
            c = int(vod_continu or 0)
        except Exception:
            c = 0
        if c <= 0:
            return '电影'
        if c > 100000:
            s = str(c)
            return '更新至%s/%s' % (s[-4:-2], s[-2:])
        return '更新至%s集' % c

    def _mk_video(self, item):
        vid = str(item.get('vod_id', '') or '')
        if not vid:
            return None
        vod_continu = item.get('vod_continu', 0)
        return {
            "vod_id": "%s/%s" % (vid, vod_continu),
            "vod_name": item.get('vod_name', ''),
            "vod_pic": _norm_pic(item.get('vod_pic', '')),
            "vod_remarks": self._fmt_remarks(vod_continu)
        }

    def homeVideoContent(self):
        """首页「更新推荐」：全站最新（sort=d_id，tid=0），剔除限制级分类。
        原实现直接 return {'list': []} -> 首页永远没有推荐，这里补齐。"""
        videos = []
        seen = set()
        # 服务端单页硬上限 50 条，剔除限制级后每页只剩 25~32 条，
        # 所以翻到第 2~3 页凑够首页推荐量（够 40 条即停，避免拖慢首页）
        try:
            for pg in ('1', '2', '3'):
                if len(videos) >= 40:
                    break
                body = {"area": "0", "year": "0", "pageSize": "100",
                        "sort": "d_id", "page": pg, "tid": "0"}
                data = self.get_cached_data('home_recommend_%s' % pg, body,
                                            '/App/IndexList/indexList')
                lst = (data or {}).get('list') or []
                if not lst:
                    break
                for item in lst:
                    if str(item.get('d_type', '')) in self.HOME_BLOCK_TYPES:
                        continue
                    v = self._mk_video(item)
                    if not v or v['vod_id'] in seen:
                        continue
                    seen.add(v['vod_id'])
                    videos.append(v)
        except Exception as e:
            print(f"获取首页推荐失败: {e}")
        # 兜底：全站接口异常时，按已声明分类逐个取最新（串行，避免并发改 self.host 造成竞态）
        if len(videos) < 10:
            for tid in ('1', '2', '4', '3', '64'):
                try:
                    body = {"area": "0", "year": "0", "pageSize": "20",
                            "sort": "d_id", "page": "1", "tid": tid}
                    d = self.get_cached_data('home_%s' % tid, body, '/App/IndexList/indexList')
                    for item in (d or {}).get('list') or []:
                        v = self._mk_video(item)
                        if not v or v['vod_id'] in seen:
                            continue
                        seen.add(v['vod_id'])
                        videos.append(v)
                except Exception as e:
                    print(f"首页推荐兜底失败[{tid}]: {e}")
                if len(videos) >= 60:
                    break
        return {'list': videos}

    def categoryContent(self, tid, pg, filter, extend):
        videos = []
        try:
            body = {
                "area": extend.get('area', '0'),
                "year": extend.get('year', '0'),
                "pageSize": "30",
                "sort": extend.get('sort', 'd_id'),
                "page": str(pg),
                "tid": tid
            }
            cache_key = f"category_{tid}_{pg}_{hash(str(body))}"
            data = self.get_cached_data(cache_key, body, '/App/IndexList/indexList')
            if data and 'list' in data:
                for item in data['list']:
                    vod_continu = item.get('vod_continu', 0)
                    remarks = self._fmt_remarks(vod_continu)
                    video = {
                        "vod_id": f"{item.get('vod_id', '')}/{vod_continu}",
                        "vod_name": item.get('vod_name', ''),
                        "vod_pic": _norm_pic(item.get('vod_pic', '')),
                        "vod_remarks": remarks
                    }
                    videos.append(video)
        except Exception as e:
            print(f"获取分类内容失败: {e}")
        return {'list': videos, 'page': int(pg), 'pagecount': 9999, 'limit': 30, 'total': 999999}

    def detailContent(self, ids):
        try:
            vod_id = ids[0].split('/')[0]
            t = str(int(time.time()))
            body1 = {"token_id": self.token_id, "vod_id": vod_id, "mobile_time": t, "token": self.token}
            qdata = self.get_data(body1, '/App/IndexPlay/playInfo')
            body2 = {"vurl_cloud_id": "2", "vod_d_id": vod_id}
            jdata = self.get_data(body2, '/App/Resource/Vurl/show')
            if not qdata or 'vodInfo' not in qdata:
                return {'list': []}
            vod = qdata['vodInfo']
            video_detail = {
                "vod_id": vod_id,
                "vod_name": vod.get('vod_name', ''),
                "vod_pic": _norm_pic(vod.get('vod_pic', '')),
                "vod_year": vod.get('vod_year', ''),
                "vod_area": vod.get('vod_area', ''),
                "vod_actor": vod.get('vod_actor', ''),
                "vod_director": vod.get('vod_director', ''),
                "vod_content": vod.get('vod_use_content', '').strip(),
                # 2026-12-03 修复：营销名「关注公众号:半糖碎光」不符合 #94
                # （vod_play_from 必须反映真实取源），且含冒号会导致壳线路分隔/显示异常。
                # 本源实际取流走 vd.wmvbo.com CDN，按域名定名为「瓜子影视」。
                "vod_play_from": "瓜子影视"
            }
            play_list = []
            if jdata and 'list' in jdata:
                for index, item in enumerate(jdata['list']):
                    if 'play' in item:
                        n, p = [], []
                        for key, value in item['play'].items():
                            if 'param' in value and value['param']:
                                n.append(key)
                                p.append(value['param'])
                        if p:
                            play_name = str(index + 1) if len(jdata['list']) != 1 else vod.get('vod_name', '')
                            play_url = f"{p[-1]}||{'@'.join(n)}"
                            play_list.append(f"{play_name}${play_url}")
            video_detail["vod_play_url"] = "#".join(play_list)
            return {'list': [video_detail]}
        except Exception as e:
            print(f"获取详情失败: {e}")
            return {'list': []}

    def searchContent(self, key, quick, pg=1):
        videos = []
        try:
            body = {"keywords": key, "order_val": "1", "page": str(pg)}
            data = self.get_data(body, '/App/Index/findMoreVod', use_cache=False)
            if data and 'list' in data:
                for item in data['list']:
                    vod_continu = item.get('vod_continu', 0)
                    remarks = '电影' if vod_continu == 0 else f'更新至{vod_continu}集'
                    videos.append({
                        "vod_id": f"{item.get('vod_id', '')}/{vod_continu}",
                        "vod_name": item.get('vod_name', ''),
                        "vod_pic": _norm_pic(item.get('vod_pic', '')),
                        "vod_remarks": remarks
                    })
        except Exception as e:
            print(f"搜索失败: {e}")
        return {'list': videos, 'page': int(pg), 'pagecount': 9999, 'limit': 30, 'total': 999999}

    # ============ 播放结果短 TTL 缓存(2026-10-27, 对齐影探/小苹果的 _play_cache) ============
    # 原实现每次 playerContent 都要联网取一次票据(实测 0.33s)，暂停/继续/重进同一集会重复打。
    # ★ 有效期实测：服务端每次都返回不同的 URL(第一段 hash 轮换)，但【旧 URL 并不立即失效】
    #   —— 90 秒后旧地址拿到的仍是 200 + 正常 m3u8。所以取 120s 这个偏保守的窗口，
    #   既吃掉了重复解析，又远早于地址可能过期的时间点。
    _PLAY_CACHE_TTL = 120.0
    _PLAY_CACHE_MAX = 60

    def _play_cache_get(self, key):
        cache = getattr(self, '_play_cache', None) or {}
        ent = cache.get(key)
        if not ent:
            return None
        if time.time() - ent[0] > self._PLAY_CACHE_TTL:
            try:
                cache.pop(key, None)
            except Exception:
                pass
            return None
        try:
            return dict(ent[1])
        except Exception:
            return ent[1]

    def _play_cache_put(self, key, val):
        cache = getattr(self, '_play_cache', None)
        if cache is None:
            cache = {}
            self._play_cache = cache
        if len(cache) >= self._PLAY_CACHE_MAX:
            for old in list(cache.keys())[:self._PLAY_CACHE_MAX // 4]:
                cache.pop(old, None)
        cache[key] = (time.time(), val)

    def playerContent(self, flag, id, vipFlags=None):
        try:
            pk = '%s|%s' % (str(flag or ''), str(id or ''))
        except Exception:
            pk = None
        if pk is not None:
            hit = self._play_cache_get(pk)
            if hit is not None:
                return hit
        res = self._playerContent_raw(flag, id, vipFlags)
        # 只缓存真正拿到播放地址的结果；解析失败的不入缓存，让下一次有机会重试
        try:
            if isinstance(res, dict) and str(res.get('url') or '').startswith('http'):
                self._play_cache_put(pk, res)
        except Exception:
            pass
        return res

    _PLAY_REFERER_FALLBACK = 'http://WJiZxLXA2.com/'

    def _play_referer(self):
        """媒体 CDN 的 Referer：优先用服务端 /App/UserInfo/getUserInfo 下发的 playRef
        （站点换值时自动跟随，参考版瓜子.py 同做法），取不到回退硬编码值。
        只请求一次并缓存，任何异常都静默回退，绝不影响取流。"""
        try:
            ref = getattr(self, '_play_ref', None)
            if ref:
                return ref
            if ref is None:
                got = ''
                try:
                    ui = self.get_data({}, '/App/UserInfo/getUserInfo')
                    if isinstance(ui, dict):
                        got = str(ui.get('playRef') or '')
                except Exception:
                    got = ''
                self._play_ref = got
                if got:
                    return got
            return self._PLAY_REFERER_FALLBACK
        except Exception:
            return self._PLAY_REFERER_FALLBACK

    def _playerContent_raw(self, flag, id, vipFlags=None):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        try:
            parts = id.split('||')
            if len(parts) < 2:
                return {"parse": 0, "playUrl": "", "url": ""}
            param_str = parts[0]
            resolutions = parts[1].split('@') if len(parts) > 1 else []
            params = {}
            for pair in param_str.split('&'):
                if '=' in pair:
                    key, value = pair.split('=', 1)
                    params[key] = value
            # 2026-12-04：取流参数对齐官方版。showOne 校验的是 vod_id，收到 vod_d_id
            # 时服务端会回 403「vod_id 不能为空」（实测命中）→ 取流空，这里统一归一化。
            if 'vod_d_id' in params and 'vod_id' not in params:
                params['vod_id'] = params.pop('vod_d_id')
            if resolutions:
                resolutions.sort(key=self._res_score, reverse=True)
                # 2026-12-04：播放 header 对齐 Jar 实战形态 —— 仅 UA，不带 Referer。
                # 实机抓包：csp_WexAiGuaZiGuard 返回的 header 只有 User-Agent: Lavf/57.83.100，
                # 非浏览器客户端带 Referer 反而不自然，可能是 CDN 风控触发点。
                for res in resolutions:
                    params['resolution'] = res
                    data = self.get_data(params, '/App/Resource/VurlDetail/showOne', use_cache=False)
                    if data and data.get('url'):
                        # 2026-12-03 修复：header 必须是 dict。旧版 json.dumps 成字符串，
                        # FongMi 壳按 dict 读 header 时拿不到 UA → CDN 直接 403。
                        return {"parse": 0, "playUrl": "", "url": data['url'],
                                "header": {"User-Agent": "Lavf/57.83.100"}}
            return {"parse": 0, "playUrl": "", "url": ""}
        except Exception as e:
            print(f"播放解析失败: {e}")
            return {"parse": 0, "playUrl": "", "url": ""}

    def isVideoFormat(self, url):
        video_formats = ['.m3u8', '.mp4', '.avi', '.mkv', '.flv', '.ts']
        return any(url.lower().endswith(fmt) for fmt in video_formats)

    def manualVideoCheck(self):
        pass

    def localProxy(self, params):
        return None

    @staticmethod
    def _res_score(value):
        """画质分档（参考 12.2 瓜子.js resolutionScore）：原实现只认纯数字，
        服务端回 "4K"/"2160" 时得分 0、会被排到 480 后面。4K/2160 优先。"""
        t = str(value or '').upper()
        for key, score in (('4K', 2160), ('2160', 2160), ('1080', 1080),
                           ('720', 720), ('480', 480)):
            if key in t:
                return score
        m = re.search(r'\d+', t)
        return int(m.group()) if m else 0

    def get_cached_data(self, cache_key, data, path):
        current_time = time.time()
        if cache_key in self.cache:
            cached_data, timestamp = self.cache[cache_key]
            if current_time - timestamp < self.cache_timeout:
                return cached_data
        result = self.get_data(data, path)
        if result:
            self.cache[cache_key] = (result, current_time)
        return result

if __name__ == '__main__':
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
