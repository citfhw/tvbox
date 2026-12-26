# -*- coding: utf-8 -*-
# 懂片帝 - TVBox / 追剧影视 通用 Python 爬虫
# 站点：https://dongpian23.com（canonical: dongpiandi.ai，#200 从 dongpian17 迁移）
# 接口：/v1/* REST API（HMAC-SHA256 请求签名，换行分隔）
# 2026-12-19 清理内联依赖 _playcache（去播放结果缓存/集序预取，单文件自包含）
# tab：最近更新/电视剧/电影/动漫/综艺/短剧（2026-12-19 去除「全部」tab）；筛选按 bootstrap.catalog_ui 落地
import sys
import json
import time
import hmac
import hashlib
import os
import requests
import threading

# ↓↓↓ TVBox Python 插件必需：base 包在上一级目录，这一行不能删 ↓↓↓
sys.path.append('..')

try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = None

# 关闭 urllib3 的 InsecureRequestWarning 只是提示性操作。
# Marco Movie 内置精简 CPython 里 requests 会降级成纯 urllib 兜底（没有 packages 属性），
# 直接访问 requests.packages.urllib3 会在 import 期抛 AttributeError 导致整源加载失败。
try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    try:
        import warnings
        warnings.filterwarnings("ignore")
    except Exception:
        pass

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

        def fetch(self, url, params=None, headers=None, cookies=None,
                  timeout=15, verify=False, encoding="utf-8", **kwargs):
            resp = _net.get(url, params=params, headers=headers,
                                cookies=cookies, timeout=timeout,
                                verify=verify, **kwargs)
            resp.encoding = encoding
            return resp


# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))


class Spider(BaseSpider):

    # 请求签名密钥（硬编码于前端 movie-card-runtime，HMAC-SHA256，消息为 方法\n路径+查询\n时间戳\n随机数）
    SIGN_KEY = "8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666"

    def PL_SKIP_PROBE(self, flag, token):
        """不参与 _playlines 详情页线路探测。
        本源每调一次 playerContent = resolve + resolve-line 两次签名请求；9 条线路并发探测
        同一 token 会让服务端「公开播放标识」互相顶掉（invalid_public_playback_id）并在几秒内
        叠出 429（retry_after_ms 可到 1 小时）。用户点哪条线路，播放时再解析哪条。"""
        return True

    # tab = bootstrap.catalog_ui.channels（对齐站点，#200）
    # 站点 7 个频道：AI找剧(recommend)/最近更新(updates)/电视剧/电影/动漫/综艺/短剧。
    # TVBox 侧用 all 承载「AI找剧」推荐流，updates 单列「最近更新」，其余按 kind。
    # 2026-12-19：按用户要求去除「全部」tab（all 频道不再出现在 tab 栏；
    # categoryContent 仍兼容 tid='all' 的旧配置请求，仅不展示入口）。
    KINDS = [
        ("updates", "最近更新"),
        ("series", "电视剧"),
        ("movie", "电影"),
        ("anime", "动漫"),
        ("variety", "综艺"),
        ("short_drama", "短剧"),
    ]

    # 筛选清单原样取自 /v1/runtime/bootstrap -> catalog_ui.catalogs（2026-12-15）
    # 各 kind 的「全部」项统一用 v=''（TVBox 硬约定）
    _AREA = [("大陆", "大陆"), ("香港", "香港"), ("台湾", "台湾"), ("日本", "日本"),
             ("韩国", "韩国"), ("欧美", "欧美"), ("英国", "英国"), ("泰国", "泰国"), ("其它", "其它")]
    _LANG = [("国语", "国语"), ("粤语", "粤语"), ("英语", "英语"), ("韩语", "韩语"),
             ("日语", "日语"), ("西班牙语", "西班牙语"), ("法语", "法语"), ("德语", "德语"),
             ("意大利语", "意大利语"), ("泰国语", "泰国语"), ("其它", "其它")]
    _YEAR = [("今年", "今年"), ("去年", "去年"), ("更早", "更早"),
             ("90年代", "90年代"), ("80年代", "80年代"), ("1980年以前", "1980年以前")]
    _SORT = [("最新", "updated_desc"), ("最热", "heat_desc")]
    _STATUS = [("全集", "全集"), ("连载中", "连载中")]
    _ORIENT = [("横屏", "横屏"), ("竖屏", "竖屏")]
    _GENRE = {
        "movie": [("喜剧", "喜剧"), ("爱情", "爱情"), ("动作", "动作"), ("犯罪", "犯罪"),
                  ("科幻", "科幻"), ("奇幻", "奇幻"), ("冒险", "冒险"), ("灾难", "灾难"),
                  ("恐怖", "恐怖"), ("惊悚", "惊悚"), ("剧情", "剧情"), ("战争", "战争"),
                  ("歌舞", "歌舞"), ("经典", "经典"), ("悬疑", "悬疑"), ("动画", "动画"),
                  ("同性", "同性"), ("网络电影", "网络电影")],
        "series": [("偶像", "偶像"), ("爱情", "爱情"), ("言情", "言情"), ("古装", "古装"),
                   ("历史", "历史"), ("玄幻", "玄幻"), ("谍战", "谍战"), ("历险", "历险"),
                   ("都市", "都市"), ("科幻", "科幻"), ("军旅", "军旅"), ("喜剧", "喜剧"),
                   ("武侠", "武侠"), ("江湖", "江湖"), ("罪案", "罪案"), ("青春", "青春"),
                   ("家庭", "家庭"), ("战争", "战争"), ("悬疑", "悬疑"), ("穿越", "穿越"),
                   ("宫廷", "宫廷"), ("神话", "神话"), ("商战", "商战"), ("警匪", "警匪"),
                   ("动作", "动作"), ("惊悚", "惊悚"), ("剧情", "剧情"), ("同性", "同性"), ("奇幻", "奇幻")],
        "anime": [("热血", "热血"), ("格斗", "格斗"), ("机战", "机战"), ("少女", "少女"),
                  ("竞技", "竞技"), ("科幻", "科幻"), ("魔幻", "魔幻"), ("爆笑", "爆笑"),
                  ("推理", "推理"), ("冒险", "冒险"), ("恋爱", "恋爱"), ("校园", "校园"),
                  ("治愈", "治愈"), ("泡面", "泡面"), ("穿越", "穿越"), ("灵异", "灵异"),
                  ("耽美", "耽美"), ("剧场版", "剧场版"), ("其它", "其它")],
        "variety": [("真人秀", "真人秀"), ("选秀", "选秀"), ("网综", "网综"), ("脱口秀", "脱口秀"),
                    ("搞笑", "搞笑"), ("竞技", "竞技"), ("情感", "情感"), ("访谈", "访谈"),
                    ("演唱会", "演唱会"), ("晚会", "晚会"), ("其它", "其它")],
        "short_drama": [("真人剧", "真人剧"), ("漫剧", "comic"), ("偶像", "偶像"), ("爱情", "爱情"),
                        ("言情", "言情"), ("古装", "古装"), ("历史", "历史"), ("玄幻", "玄幻"),
                        ("谍战", "谍战"), ("都市", "都市"), ("历险", "历险"), ("科幻", "科幻"),
                        ("军旅", "军旅"), ("喜剧", "喜剧"), ("武侠", "武侠"), ("江湖", "江湖"),
                        ("罪案", "罪案"), ("青春", "青春"), ("家庭", "家庭"), ("战争", "战争"),
                        ("悬疑", "悬疑"), ("穿越", "穿越"), ("宫廷", "宫廷"), ("神话", "神话"),
                        ("商战", "商战"), ("警匪", "警匪"), ("动作", "动作"), ("惊悚", "惊悚"),
                        ("剧情", "剧情"), ("同性", "同性")],
    }

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.host = "https://dongpian23.com"
        self.name = "懂片帝"
        self.ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36"
        self.session = requests.Session()
        self.account = ""
        self.password = ""
        self.cookie_str = ""
        self._logged_in = False
        self._login_lock = threading.Lock()
        self._login_block_until = 0
        # 播放解析：同一集 token 的 _resolve_play 串行化（并发 resolve 会让服务端
        # 公开播放标识互相顶掉 → invalid_public_playback_id），429 后短冷却
        self._tok_locks = {}
        self._tok_locks_guard = threading.Lock()
        self._resolve_block_until = 0
        self._last_resolve_code = ""
        self._last_resolve_err = ""
        self._lines_cache = {}
        self._lines_cache_ts = {}   # token -> 最近一次 GET resolve 的时间（45s 内复用线路/票据，省 3s 起播）
        # 2026-12-26：对齐 MyDouyin 内置懂片帝插件 v0.1.7，支持服务端轮换 HMAC 密钥后自动从前端 bundle 自愈
        self._sign_key = self.SIGN_KEY
        self._sign_key_lock = threading.Lock()

    def init(self, extend=""):
        try:
            super().init(extend)
        except Exception:
            pass
        try:
            if not extend:
                extend = getattr(self, 'extend', '')
            if isinstance(extend, str):
                try:
                    ext = json.loads(extend) if extend.strip() else {}
                except Exception:
                    ext = {}
            elif isinstance(extend, dict):
                ext = extend
            else:
                ext = {}
            self.host = ext.get("host", self.host).rstrip("/")
            self.name = ext.get("name", self.name)
            self.ua = ext.get("ua", self.ua)
            # 账号配置：官方线路需登录播放，支持 account/password 或直接给 cookie
            self.account = ext.get("account", self.account)
            self.password = ext.get("password", self.password)
            self.cookie_str = ext.get("cookie", self.cookie_str)
            # 本地加速代理开关（ext 传 accel=0 关闭，回落直链）；只对 wikjdd.cn 线路生效
            self.accel = str(ext.get("accel", "1")).strip().lower() not in ("0", "false", "no", "off")
            if self.cookie_str:
                self._apply_cookie(self.cookie_str)
                self._logged_in = True
            print("懂片帝 init: host={}, name={}".format(self.host, self.name))
        except Exception as e:
            print("懂片帝 init error: {}".format(e))

    # ================= 登录会话 =================

    def _apply_cookie(self, cookie_str):
        try:
            for kv in cookie_str.split(";"):
                kv = kv.strip()
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    self.session.cookies.set(k.strip(), v.strip())
        except Exception as e:
            print("懂片帝 apply cookie error: {}".format(e))

    def _login(self):
        """账号密码登录，成功后会话cookie保存在 session 中"""
        if not self.account or not self.password:
            return False
        try:
            path = "/v1/users/password/login"
            headers = self._headers("POST", path, "")
            headers["Content-Type"] = "application/json"
            resp = self.session.post(self.host + path, headers=headers,
                                     json={"account": self.account, "password": self.password},
                                     timeout=15, verify=False)
            data = json.loads(resp.text)
            if resp.status_code == 200 and not data.get("error"):
                self._logged_in = True
                print("懂片帝 login ok: {}".format(self.account))
                return True
            print("懂片帝 login fail: {}".format(resp.text[:200]))
        except Exception as e:
            print("懂片帝 login error: {}".format(e))
        return False

    def _anonymous_login(self):
        """注册匿名(游客)会话：POST /v1/users/anonymous，服务端种 ai_movie_session cookie。
        官方线路按游客账号配额计费，有游客会话即可免登录播放。"""
        try:
            import uuid
            path = "/v1/users/anonymous"
            headers = self._headers("POST", path, "")
            headers["Content-Type"] = "application/json"
            anon_id = "web_{}".format(uuid.uuid4())
            resp = self.session.post(self.host + path, headers=headers,
                                     json={"anonymous_id": anon_id},
                                     timeout=15, verify=False)
            if resp.status_code in (200, 201):
                self._logged_in = True
                self._login_block_until = 0
                print("懂片帝 anonymous session ok: {}".format(anon_id))
                return True
            # 429 限流（retry_after_ms 可能长达 1 小时）：记冷却时间，期间别再打登录口
            if resp.status_code == 429:
                wait = 60
                try:
                    j = resp.json()
                    ra = (j.get("error") or {}).get("retry_after_ms") or j.get("retry_after_ms")
                    if ra:
                        wait = max(30, min(3600, int(ra) // 1000))
                except Exception:
                    pass
                self._login_block_until = time.time() + wait
            print("懂片帝 anonymous fail: {} {}".format(resp.status_code, resp.text[:200]))
        except Exception as e:
            print("懂片帝 anonymous error: {}".format(e))
        return False

    def _ensure_login(self):
        if self._logged_in:
            return True
        if time.time() < getattr(self, "_login_block_until", 0):
            return False
        # 并发去重：多个线程可能同时走到这里（并发解析路径），
        # 原实现无锁 → 同屏并发建 4 个匿名会话并触发站点 429。加锁+双检只建一个。
        with self._login_lock:
            if self._logged_in:
                return True
            if time.time() < getattr(self, "_login_block_until", 0):
                return False
            # 优先账号密码登录（配额更高），否则注册匿名游客会话
            if self.account and self.password:
                return self._login()
            return self._anonymous_login()

    # ================= 签名请求 =================

    def _headers(self, method, path, search):
        ts = str(int(time.time() * 1000))
        nonce = os.urandom(16).hex()
        msg = "{}\n{}{}\n{}\n{}".format(method, path, search, ts, nonce)
        sign = hmac.new(self._sign_key.encode(), msg.encode(), hashlib.sha256).hexdigest()
        try:
            from urllib.parse import urlparse
            site_host = urlparse(self.host).netloc
        except Exception:
            site_host = ""
        return {
            "User-Agent": self.ua,
            "Accept": "application/json",
            "X-AI-Movie-Site-Host": site_host,
            "x-ai-movie-client-name": "movie-search-frontend",
            "x-ai-movie-client-version": "1.0.0",
            "x-ai-movie-build-version": "dongpiandi-v2026.12.14.3-episode-fullscreen-fb7a7813c5dd-web",
            "x-ai-movie-protocol-version": "2026-07-05.library-v2.playback-v1",
            "x-ai-movie-timestamp": ts,
            "x-ai-movie-nonce": nonce,
            "x-ai-movie-signature": sign,
        }

    @staticmethod
    def _is_invalid_sign(body):
        return "invalid_request_signature" in str(body or "")

    @classmethod
    def _extract_sign_key(cls, js):
        """从前端 runtime bundle 提取 64~68 位 hmac 密钥（对齐 MyDouyin 内置插件）"""
        import re
        def _ok(s):
            return bool(s) and len(set(s)) > 1
        idx = js.find("x-ai-movie-signature")
        if idx >= 0:
            m = re.search(r'["\']([0-9a-f]{64,68})["\']',
                          js[max(0, idx - 512):idx + 1024])
            if m and _ok(m.group(1)):
                return m.group(1)
        for m in re.finditer(r'["\']([0-9a-f]{64,68})["\']', js):
            if _ok(m.group(1)):
                return m.group(1)
        return ""

    def _refresh_sign_key(self, failed_key):
        """401 invalid_request_signature 时刷新密钥并重试一次；不成功则保持原密钥"""
        with self._sign_key_lock:
            if self._sign_key != failed_key:
                return True
            try:
                from urllib.parse import urljoin
                import re
                r = self.session.get(self.host + "/", headers={"User-Agent": self.ua},
                                     timeout=12, verify=False)
                if r.status_code != 200:
                    return False
                html = r.text
                refs = []
                for pat in (r'(?:src|href)=["\']([^"\']*movie-card-runtime-[^"\']*\.js[^"\']*)["\']',
                            r'(?:src|href)=["\']([^"\']*assets/[^"\']+\.js[^"\']*)["\']'):
                    for m in re.finditer(pat, html, re.I):
                        u = urljoin(self.host + "/", m.group(1))
                        if u not in refs:
                            refs.append(u)
                for u in refs[:6]:
                    try:
                        jr = self.session.get(u, headers={"User-Agent": self.ua},
                                              timeout=12, verify=False)
                        if jr.status_code != 200:
                            continue
                        key = self._extract_sign_key(jr.text)
                        if key and key != failed_key:
                            self._sign_key = key
                            print("懂片帝 sign key rotated ok")
                            return True
                    except Exception:
                        continue
            except Exception as e:
                print("懂片帝 refresh sign key error: {}".format(e))
        return False

    def _note_http_429(self, resp):
        """HTTP 429 且响应非 JSON 时也能记冷却（避免连续打接口）"""
        ms = 0
        try:
            d = json.loads(resp.text)
            if isinstance(d, dict):
                err = d.get("error") if isinstance(d.get("error"), dict) else d
                ms = err.get("retry_after_ms") or 0
        except Exception:
            pass
        if not ms:
            try:
                ra = resp.headers.get("Retry-After") or ""
                if ra.isdigit():
                    ms = int(ra) * 1000
            except Exception:
                pass
        self._note_rate_limit({"retry_after_ms": ms})

    def _note_rate_limit(self, err):
        """接口 429 记短冷却，冷却期内不反复重试（避免把限流打成更久）。"""
        wait = 30
        try:
            ms = err.get("retry_after_ms") or 0
            if ms:
                wait = int(ms) // 1000
        except Exception:
            pass
        wait = max(5, min(300, wait))
        self._resolve_block_until = max(getattr(self, "_resolve_block_until", 0),
                                       time.time() + wait)

    def _get(self, path, search=""):
        url = self.host + path + search
        for attempt in range(2):
            try:
                used_key = self._sign_key
                resp = self.session.get(url, headers=self._headers("GET", path, search),
                                        timeout=15, verify=False)
                if resp.status_code == 401 and self._is_invalid_sign(resp.text):
                    if attempt == 0 and self._refresh_sign_key(used_key):
                        continue
                    return {}
                if resp.status_code == 429:
                    self._note_http_429(resp)
                d = json.loads(resp.text)
                if isinstance(d, dict) and isinstance(d.get("error"), dict) \
                        and (d["error"].get("statusCode") == 429 or d["error"].get("status") == 429):
                    self._note_rate_limit(d["error"])
                return d
            except Exception as e:
                print("懂片帝 _get error {}: {}".format(path, e))
                return {}
        return {}

    def _get_retry(self, path, search, tries=3):
        """#200：站点对高频请求会临时熔断（200 但 cards/source_statuses 全部 failed）。
        空结果时退避重试，避免筛选/首页误判成空页。"""
        last = {}
        for i in range(tries):
            d = self._get(path, search)
            last = d
            cards = d.get("cards") if isinstance(d, dict) else None
            if cards:
                return d
            # 熔断判定：source_statuses 里没有任何一个源是 ok（全 failed）才退避重试。
            # ★ 2026-12-19：旧写法 all(status == "ok") 会被 "skipped"（未启用源）误判成熔断，
            #   /v1/feed/home 实际返回 ["ok","ok","ok","ok","skipped"] 且无顶层 cards（内容在
            #   sections[].cards），曾导致每次首页推荐白等 1.5s+3s 退避（总耗时 10~13s，超插件预算）。
            statuses = d.get("source_statuses") or []
            if statuses and any(s.get("status") == "ok" for s in statuses):
                return d  # 服务端确认真的空（不是熔断）
            if isinstance(d, dict) and d.get("sections"):
                return d  # 首页 feed：有 sections 即为有效响应
            if i < tries - 1:
                time.sleep(1.5 * (i + 1))  # 熔断退避 1.5s/3s，压站过快时自愈
        return last

    def _post(self, path, search, body):
        url = self.host + path + search
        for attempt in range(2):
            try:
                used_key = self._sign_key
                headers = self._headers("POST", path, search)
                headers["Content-Type"] = "application/json"
                resp = self.session.post(url, headers=headers,
                                         json=body, timeout=15, verify=False)
                if resp.status_code == 401 and self._is_invalid_sign(resp.text):
                    if attempt == 0 and self._refresh_sign_key(used_key):
                        continue
                    return {}
                if resp.status_code == 429:
                    self._note_http_429(resp)
                try:
                    d = json.loads(resp.text)
                except Exception:
                    print("懂片帝 _post 非JSON {}: status={} body={}".format(
                        path, resp.status_code, resp.text[:120]))
                    return {}
                if isinstance(d, dict) and isinstance(d.get("error"), dict) \
                        and (d["error"].get("statusCode") == 429 or d["error"].get("status") == 429):
                    self._note_rate_limit(d["error"])
                return d
            except Exception as e:
                print("懂片帝 _post error {}: {}".format(path, e))
                return {}
        return {}

    def _resolve_line(self, ticket, retried=False):
        """resolve-line 二次解析，遇登录要求时自动登录重试一次"""
        d2 = self._post("/v1/playback/resolve-line", "?view=compact", {"ticket": ticket})
        if d2.get("code") == "playback_user_session_required" and not retried:
            if self._ensure_login():
                d2 = self._post("/v1/playback/resolve-line", "?view=compact", {"ticket": ticket})
        line = d2.get("line", {}) or {}
        self._last_resolve_code = str(d2.get("code") or "")
        _err = d2.get("error") if isinstance(d2.get("error"), dict) else {}
        self._last_resolve_err = str(_err.get("code") or "")
        if not line.get("url"):
            print("懂片帝 resolve-line 无url: code={} err={} msg={}".format(
                d2.get("code"), str(d2.get("error") or "")[:140], str(d2.get("message") or "")[:80]))
        return line

    # ================= TVBox 接口 =================

    def _fvals(self, pairs):
        """把 (标签,值) 列表转成 TVBox 筛选项；「全部」用空值 v=''。"""
        vals = [{"n": "全部", "v": ""}]
        for n, v in pairs:
            vals.append({"n": n, "v": v})
        return vals

    def homeContent(self, filter):
        classes = []
        for tid, tname in self.KINDS:
            classes.append({"type_id": tid, "type_name": tname})

        filters = {}
        if filter:
            for tid, _ in self.KINDS:
                rows = []
                if tid in ("all", "updates"):
                    # 聚合频道：只给排序，避免跨 kind 的分类筛选产生空结果
                    rows.append({"key": "sort", "name": "排序", "value": self._fvals(self._SORT)})
                elif tid in self._GENRE:
                    rows.append({"key": "genre", "name": "分类", "value": self._fvals(self._GENRE[tid])})
                    rows.append({"key": "area", "name": "地区", "value": self._fvals(self._AREA)})
                    rows.append({"key": "language", "name": "语言", "value": self._fvals(self._LANG)})
                    rows.append({"key": "year", "name": "年份", "value": self._fvals(self._YEAR)})
                    if tid == "short_drama":
                        rows.append({"key": "status", "name": "状态", "value": self._fvals(self._STATUS)})
                        rows.append({"key": "orientation", "name": "形式", "value": self._fvals(self._ORIENT)})
                    rows.append({"key": "sort", "name": "排序", "value": self._fvals(self._SORT)})
                filters[tid] = rows
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        # 首页推荐：大家都在看（日榜快照）
        data = self._get_retry("/v1/feed/home", "?scope=public&mode=preview&sections=3&cards=12")
        videos = []
        for sec in data.get("sections", []):
            if sec.get("id") == "feed_sec_everyone_watching" or sec.get("type") == "trend":
                for card in sec.get("cards", []):
                    videos.append(self._parse_card(card))
                break
        if not videos:
            for sec in data.get("sections", []):
                for card in sec.get("cards", []):
                    videos.append(self._parse_card(card))
                if videos:
                    break
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        # #200：站点筛选值全部走 catalog 查询参数，弃用已失效的 sort=trending&window=day
        from urllib.parse import urlencode
        params = {"intent": "latest_catalog", "page": pg, "limit": 20}
        if tid and tid not in ("all", "updates"):
            params["kind"] = tid
        # 默认排序：最近更新用 updated_desc，其余用 heat 最热
        params["sort"] = "updated_desc" if tid == "updates" else "heat_desc"
        # 站点筛选参数：genre/area/language/year/sort/status/orientation
        if extend:
            for k in ("genre", "area", "language", "year", "sort", "status", "orientation"):
                v = extend.get(k)
                if v:  # 「全部」传空串，跳过
                    params[k] = v

        search = "?" + urlencode(params)
        data = self._get_retry("/v1/browse/catalog", search)

        videos = []
        for card in data.get("cards", []):
            videos.append(self._parse_card(card))

        pagination = data.get("pagination", {}) or {}
        has_more = bool(pagination.get("has_more"))
        try:
            page = int(pg)
        except Exception:
            page = 1
        pagecount = page + 1 if has_more else page

        return {
            "page": page,
            "pagecount": pagecount,
            "limit": 20,
            "total": pagecount * 20,
            "list": videos,
        }

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, list) else ids
        data = self._get("/v1/catalog/" + vid)
        card = data.get("card", data) if isinstance(data, dict) else {}

        episodes = card.get("episodes") or []
        # 详情内嵌剧集不全时，走剧集分页接口补齐
        episode_count = card.get("episode_count") or len(episodes)
        if episode_count > len(episodes):
            episodes = self._fetch_all_episodes(vid, episodes)

        play_urls = []
        for ep in episodes:
            title = ep.get("title") or ep.get("display_name") or "第{}集".format(ep.get("number", ""))
            token = ep.get("token", "")
            if token:
                play_urls.append("{}${}".format(title, token))

        vod = self._parse_card(card)
        vod["vod_id"] = vid

        # 用第1集 token 拉取线路列表，把官方线路写到播放来源，可切换播放
        lines = []
        if episodes:
            first_token = episodes[0].get("token", "")
            if first_token:
                rdata = self._get("/v1/playback/resolve/" + first_token, "?view=compact")
                lines = rdata.get("line_options", []) or []
        # 只保留官方线路，屏蔽普通资源站线路
        lines = [ln for ln in lines if self._is_official_line(ln)]
        # 4K线路排到最前面（稳定排序，其余保持接口返回顺序）
        lines.sort(key=lambda ln: 0 if "4K" in (ln.get("label") or "").upper() else 1)

        if lines and play_urls:
            froms = []
            urls_per_line = []
            used_names = {}
            for ln in lines:
                line_id = ln.get("id", "")
                if not line_id:
                    continue
                label = ln.get("label") or ln.get("play_from") or ln.get("provider_id") or "线路"
                label = self._short_line_name(label)
                # 同名线路去重（加序号）
                if label in used_names:
                    used_names[label] += 1
                    label = "{}{}".format(label, used_names[label])
                else:
                    used_names[label] = 1
                froms.append(label)
                eps_urls = []
                for pu in play_urls:
                    title, token = pu.split("$", 1)
                    eps_urls.append("{}${}@@{}".format(title, token, line_id))
                urls_per_line.append("#".join(eps_urls))
            if froms:
                vod["vod_play_from"] = "$$$".join(froms)
                vod["vod_play_url"] = "$$$".join(urls_per_line)
            else:
                vod["vod_play_from"] = self.name
                vod["vod_play_url"] = "#".join(play_urls)
        else:
            vod["vod_play_from"] = self.name
            vod["vod_play_url"] = "#".join(play_urls)
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg=1):
        try:
            from urllib.parse import quote
            q = quote(key)
        except Exception:
            q = key
        # #200：显式给 intent=catalog_search（站点据此选搜索数据源），并抗熔断重试
        data = self._get_retry("/v1/browse/catalog",
                               "?q={}&page={}&limit=20&intent=catalog_search".format(q, pg))
        videos = []
        for card in data.get("cards", []):
            videos.append(self._parse_card(card))
        return {"list": videos}

    def playerContent(self, flag, id, vipFlags=None):
        return self._resolve_play(flag, id, vipFlags)

    def _resolve_play(self, flag, id, vipFlags=None):
        token = str(id or "").split("@@", 1)[0]
        lk = None
        try:
            with self._tok_locks_guard:
                lk = self._tok_locks.get(token)
                if lk is None:
                    if len(self._tok_locks) > 64:
                        self._tok_locks.clear()
                    lk = threading.Lock()
                    self._tok_locks[token] = lk
        except Exception:
            lk = None
        if lk is None:
            return self._resolve_play_inner(flag, id, vipFlags)
        with lk:
            return self._resolve_play_inner(flag, id, vipFlags)

    def _resolve_play_inner(self, flag, id, vipFlags=None):
        token = id
        line_id = ""
        # 详情页写入的格式：token@@线路ID（用于切换播放来源）
        if "@@" in id:
            token, line_id = id.split("@@", 1)

        blocked = time.time() < getattr(self, "_resolve_block_until", 0)
        lines = []
        if blocked:
            # 429 冷却期内不再打接口：用该集上次拿到的线路列表直接走直链兜底
            lines = list(self._lines_cache.get(token) or [])
        else:
            _cached = self._lines_cache.get(token)
            try:
                _age = time.time() - float((self._lines_cache_ts or {}).get(token) or 0)
            except Exception:
                _age = 1e9
            if _cached and _age < 45:
                # 同 token 45s 内刚 resolve 过（详情页自动起播/切换线路）：直接复用线路与票据，
                # 省一次 GET resolve（手机实测 2.5~3.5s，壳 18s 无起播自动换线，起播越快越稳）；
                # 票据失效时下面的 invalid_public_playback_id/internal_error 分支会重拉一次新的
                lines = list(_cached)
            else:
                data = self._get("/v1/playback/resolve/" + token, "?view=compact")
                lines = data.get("line_options", []) or []
                if lines:
                    try:
                        if len(self._lines_cache) > 32:
                            self._lines_cache.clear()
                            self._lines_cache_ts.clear()
                        self._lines_cache[token] = list(lines)
                        self._lines_cache_ts[token] = time.time()
                    except Exception:
                        pass
            blocked = time.time() < getattr(self, "_resolve_block_until", 0)

        play_url = ""
        url_kind = ""

        # 指定线路：按 line_id（或 flag 匹配 label）精确选中
        target = None
        if line_id:
            for ln in lines:
                if ln.get("id") == line_id:
                    target = ln
                    break
        if target is None and flag and flag != self.name:
            for ln in lines:
                if (ln.get("label") or "") == flag or (ln.get("play_from") or "") == flag \
                        or self._short_line_name(ln.get("label") or "") == flag:
                    target = ln
                    break

        want_line = bool(line_id) or bool(flag and flag != self.name)
        from_target = False
        if target is not None:
            raw_u = str(target.get("url") or "")
            if raw_u.startswith("resolve://"):
                if not blocked:
                    ticket = raw_u[len("resolve://"):]
                    line = self._resolve_line(ticket)
                    # 公开播放标识被并发/上次请求顶掉（invalid_public_playback_id）或上游 500（internal_error）：
                    # 重拉一次 resolve 换新票据再试一次
                    if not line.get("url") and (self._last_resolve_code == "invalid_public_playback_id"
                                                or self._last_resolve_err == "internal_error") \
                            and time.time() >= getattr(self, "_resolve_block_until", 0):
                        data2 = self._get("/v1/playback/resolve/" + token, "?view=compact")
                        lines2 = data2.get("line_options", []) or []
                        tgt2 = None
                        for ln in lines2:
                            if ln.get("id") == target.get("id"):
                                tgt2 = ln
                                break
                        t2 = str((tgt2 or {}).get("url") or "")
                        if t2.startswith("resolve://") and t2[len("resolve://"):] != ticket:
                            line = self._resolve_line(t2[len("resolve://"):])
                    if line.get("url") and _media_ok(line.get("url"), line.get("url_kind")):
                        play_url = line["url"]
                        url_kind = line.get("url_kind", "")
                        from_target = True
            elif raw_u.startswith("http") and _media_ok(raw_u, target.get("url_kind")):
                # 直链（免解析）：直接播，绝不把直链当 resolve 票据去调 resolve-line
                # （[4K官方C 之外的] 抢先版/正式版 line_options 里官方线给的就是 https 直链，
                #   误当票据提交会返回 invalid_public_playback_id 并白耗限流配额）
                play_url = raw_u
                url_kind = target.get("url_kind") or "m3u8"
                from_target = True

        # 回退候选：官方线路优先，全部失败才轮到普通线路（保证能播）
        official_lines = [ln for ln in lines if self._is_official_line(ln)]
        fallback_lines = official_lines + [ln for ln in lines if ln not in official_lines]

        # 未指定线路或指定线路失败：最多再试 2 条候选（防 429 风暴），限流即停
        if not play_url and not blocked and time.time() >= getattr(self, "_resolve_block_until", 0):
            candidates = [ln for ln in fallback_lines if ln.get("selected")] or fallback_lines
            tried = 0
            for ln in candidates:
                if time.time() < getattr(self, "_resolve_block_until", 0):
                    break
                if ln is target:
                    continue
                raw_u = str(ln.get("url") or "")
                if raw_u.startswith("http"):
                    if _media_ok(raw_u, ln.get("url_kind")):
                        play_url = raw_u
                        url_kind = ln.get("url_kind") or "m3u8"
                        break
                    continue
                if not raw_u.startswith("resolve://"):
                    continue
                tried += 1
                line = self._resolve_line(raw_u[len("resolve://"):])
                if line.get("url") and _media_ok(line.get("url"), line.get("url_kind")):
                    play_url = line["url"]
                    url_kind = line.get("url_kind", "")
                    break
                if tried >= 2:
                    break

        # 最后兜底：免解析的 m3u8 直链线路（普通线路，按返回顺序）
        if not play_url:
            for ln in fallback_lines:
                raw_u = str(ln.get("url") or "")
                if ln.get("url_kind") == "m3u8" and not ln.get("resolve_required") \
                        and _media_ok(raw_u, "m3u8"):
                    play_url = raw_u
                    url_kind = "m3u8"
                    break

        # 4K官方C 等 wikjdd.cn 线路单连接被限速 → 套本地并行加速代理（失败/关闭自动回落直链）
        # 直链 m3u8 路径无 .m3u8 后缀（专享4K-Y / 1080P-专享U）→ 本地中转清单，让播放器按 HLS 解析
        if play_url and getattr(self, "accel", True):
            try:
                play_url = _px_wrap_url(play_url, url_kind)
            except Exception:
                pass

        return {
            "parse": 0,
            "playUrl": "",
            "url": play_url,
            "header": {"User-Agent": self.ua},
        }

    # ↓↓↓ TVBox 框架 base.spider 抽象方法必须实现，缺失会导致实例化失败 ↓↓↓
    def getName(self):
        return self.name

    def localProxy(self, param):
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def destroy(self):
        pass

    # ================= 工具方法 =================

    def _short_line_name(self, label):
        """线路显示名简化：'1080P-官方Z · 普通话' -> '官方Z'；
        含4K的保留4K前缀以区分（'4K海外-官方C' -> '4K官方C'）；其他原样返回"""
        if "官方" in label:
            base = label.split("·")[0].strip()
            for seg in reversed(base.split("-")):
                if "官方" in seg:
                    name = seg.strip()
                    if "4K" in base.upper() and not name.upper().startswith("4K"):
                        name = "4K" + name
                    return name
        return label

    def _is_official_line(self, ln):
        """官方线路：label含"官方"，或 provider_id 为 official-*/bytevod-*"""
        label = ln.get("label") or ""
        provider = (ln.get("provider_id") or "").lower()
        if "官方" in label:
            return True
        if provider.startswith("official") or provider.startswith("bytevod"):
            return True
        return False

    def _fetch_all_episodes(self, vid, inline_eps):
        episodes = list(inline_eps)
        try:
            offset = len(episodes)
            while True:
                data = self._get("/v1/catalog/{}/episodes".format(vid),
                                 "?limit=48&offset={}".format(offset))
                eps = data.get("episodes", []) or []
                if not eps:
                    break
                episodes.extend(eps)
                page_info = data.get("episode_pagination", {}) or {}
                if not page_info.get("has_more"):
                    break
                offset += len(eps)
        except Exception as e:
            print("懂片帝 fetch episodes error: {}".format(e))
        return episodes

    def _parse_card(self, card):
        remarks = card.get("remarks", "") or ""
        heat = card.get("heat_value")
        return {
            "vod_id": str(card.get("id", "")),
            "vod_name": card.get("title", "") or card.get("normalized_title", ""),
            "vod_pic": card.get("poster_url", "") or card.get("backdrop_url", ""),
            "vod_remarks": remarks,
            "vod_year": str(card.get("year", "") or ""),
            "vod_area": card.get("area", "") or "",
            "vod_director": "、".join(card.get("directors", []) or []),
            "vod_actor": "、".join(card.get("actors", []) or []),
            "vod_content": card.get("content", "") or card.get("description", "") or card.get("blurb", ""),
        }


# ============================================================================
# 本地加速代理：分片 Range 分块并行 + 流式回传（2026-12-15，#201）
# ----------------------------------------------------------------------------
# 症状：4K官方C（lf1.wikjdd.cn 清单 + p3.wikjdd.cn 伪 PNG 分片）单连接仅 70~250KB/s，
#       而片源码率 ~515KB/s（4.12GB/143min）→ 播放器缓冲只减不增，频繁卡顿。
# 实测：p3 分片支持 Range（206），同一片拆 3 块并行 2.87MB/13.7s；
#       多连接可叠加（单连接限速，不是本机/单 IP 问题）。
# 实测（手机 WiFi）：p3 单连接 ~50~80KB/s 且波动大；单分片 8 路并发 300~450KB/s，
#       仍与高码率分片(~450KB/s)持平 → 边下边播时缓冲不增，频繁 basePause。
# 做法：
#  1) 分片 [start,end] 切成 96KB 小块（首块 64KB 起播更快）、10 路滑动窗口并行 Range 拉取，
#     按序流式回传（小块避免 384KB 整块被慢连接拖住 = 队头阻塞）；
#  2) 播放器是「一片下完再要下一片」的串行请求：代理在播放位置之后后台预取 2 片
#     （6 路并发，落 LRU 缓存），播放器请求到已预取片时直接内存命中 → 建立多片缓冲；
#  3) 线程本地 Session 复用 TCP+TLS；清单也小块并行拉。
# 开关：ext 里 accel=0 关闭；端口起不来/任何异常自动回落直链。
# ============================================================================
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin
from urllib.request import Request as _PxRequest, urlopen as _px_urlopen
import base64 as _px_b64
import re as _px_re
import ssl as _px_ssl
import socketserver as _px_ss
from http.server import BaseHTTPRequestHandler as _PxBHR

_PX_SSL = _px_ssl._create_unverified_context()
_PX_TLS = threading.local()
_PX_PORT = 0
_PX_LOCK = threading.Lock()
_PX_CHUNK = 96 * 1024           # 当前分片每块 96KB（小块抗单连接慢/抖动，不拖队头）
_PX_FIRST = 64 * 1024           # 首块更小：首字节等待砍半（160KB 实测 1.5~4.4s）
_PX_CONC = 10                   # 当前分片并行连接数
_PX_POOL = None
_PX_WORKERS = 56                # 全局并发上限（当前片 10 + 预取 3 片×9 + 清单分段余量）
_PX_PF_CONC = 9                 # 后台预取分片的并行连接数（C9 实测 6 路拉 4.85MB 用 18.87s=257KB/s < 码率）
_PX_PF_CHUNK = 96 * 1024        # 后台预取每块大小（缩短单请求队头，慢块不拖整片）
_PX_PF_AHEAD = 3                # 后台预取紧跟播放位置之后 3 片（并行 3 片各自 9 路，建多片缓冲）
_PX_SEQ = {}                    # 清单 url -> [(分片 url, 起始偏移, 长度), ...]
_PX_SEQ_LOCK = threading.Lock()
_PX_SEG = OrderedDict()         # (url, start, end) -> bytes（已完成分片 LRU）
_PX_SEG_SIZE = [0]
_PX_SEG_LOCK = threading.Lock()
_PX_SEG_MAX = 6                 # 最多缓存 6 片（当前片 + 预取 3 片 + 余量）
_PX_SEG_BYTES = 44 * 1024 * 1024
_PX_PF = {}                     # 清单 url -> {"last": 播放位置, "next": 下一个待预取索引, "run": bool}
_PX_PF_LOCK = threading.Lock()
_PX_INFLIGHT = {}               # (url, start, end) -> Event（后台预取进行中，前台同片请求等它）
_PX_INFLIGHT_LOCK = threading.Lock()
_PX_PL_CACHE = {}               # 清单 url -> (时间, 原始文本)：60s 内重试/回切秒回，不重复拉 827KB
_PX_PL_TTL = 60
_PX_CACHE_LIMIT = 20 * 1024 * 1024   # 单分片超过 20MB 不落缓存（仍流式回传）
_PX_CT = "application/vnd.apple.mpegurl"
_PX_HOSTS = ("wikjdd.cn",)      # 只对这些 CDN 的线路启用
_PX_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36")
_PX_LOGN = [0]


def _px_log(msg):
    """代理诊断日志（只打前若干条，避免刷屏；logcat 里 tag=python.stdout）。"""
    try:
        print("懂片帝 px: " + str(msg))
    except Exception:
        pass


def _px_should_log():
    if _PX_LOGN[0] < 40:
        _PX_LOGN[0] += 1
        return True
    return False


def _px_pool():
    global _PX_POOL
    if _PX_POOL is None:
        _PX_POOL = ThreadPoolExecutor(max_workers=_PX_WORKERS)
    return _PX_POOL


def _px_b64e(s):
    return _px_b64.urlsafe_b64encode(str(s).encode("utf-8")).decode("ascii").rstrip("=")


def _px_b64d(s):
    s = str(s)
    return _px_b64.urlsafe_b64decode((s + "=" * (-len(s) % 4)).encode("ascii")).decode("utf-8")


def _px_cache_get(k):
    with _PX_SEG_LOCK:
        d = _PX_SEG.get(k)
        if d is not None:
            _PX_SEG.move_to_end(k)
        return d


def _px_cache_put(k, data):
    with _PX_SEG_LOCK:
        old = _PX_SEG.pop(k, None)
        if old is not None:
            _PX_SEG_SIZE[0] -= len(old)
        _PX_SEG[k] = data
        _PX_SEG_SIZE[0] += len(data)
        while _PX_SEG and (len(_PX_SEG) > _PX_SEG_MAX or _PX_SEG_SIZE[0] > _PX_SEG_BYTES):
            _k, _v = _PX_SEG.popitem(last=False)
            _PX_SEG_SIZE[0] -= len(_v)


def _px_fetch_seg(u, off, ln, cancel=None):
    """后台预取整片：按 _PX_PF_CHUNK 切块、_PX_PF_CONC 路滑动窗口并行 Range 拉回，按序拼好。
    cancel 置位 → 立刻停手返回 None（预取失败不影响播放，播到该片时照常流式取）。"""
    if ln <= 0 or ln > _PX_CACHE_LIMIT:
        return None
    if cancel is None:
        cancel = threading.Event()
    end = off + ln - 1
    from collections import deque
    pending = deque()
    out = bytearray()
    cur = [off]

    def _fill():
        while len(pending) < _PX_PF_CONC and cur[0] <= end and not cancel.is_set():
            s = cur[0]
            e = min(end, s + _PX_PF_CHUNK - 1)
            pending.append((s, e, _px_pool().submit(_px_get_chunk, u, s, e, cancel)))
            cur[0] = e + 1

    _fill()
    try:
        while pending:
            if cancel.is_set():
                return None
            s, e, fut = pending.popleft()
            try:
                d = fut.result()
            except Exception:
                cancel.set()
                pending.clear()
                return None
            if not d or len(d) != e - s + 1:
                cancel.set()
                pending.clear()
                return None
            out.extend(d)
            _fill()
        if cancel.is_set():
            return None
        return bytes(out) if len(out) == ln else None
    except Exception:
        cancel.set()
        return None


def _px_pf_kick(pl, idx):
    """第 idx 片已交付（流式或缓存命中）后调用：后台并行预取 [idx+1, idx+AHEAD] 片。
    预取只在「当前片已下发完」后才开始，避免和正在看的那片抢带宽（手机实测抢带宽会让起播超时换线）。"""
    if not pl or idx < 0:
        return
    try:
        with _PX_PF_LOCK:
            st = _PX_PF.get(pl)
            if st is None:
                if len(_PX_PF) > 16:
                    _PX_PF.clear()
                st = {"last": idx, "next": idx + 1, "run": False, "stop": None, "gen": 0, "jobs": 0}
                _PX_PF[pl] = st
            if idx > st["last"]:
                st["last"] = idx
            if st["next"] < idx + 1:
                st["next"] = idx + 1
            if st.get("run") and st.get("stop") is not None and not st["stop"].is_set():
                return
            st["gen"] = int(st.get("gen") or 0) + 1
            gen = st["gen"]
            ev = threading.Event()
            st["stop"] = ev
            st["jobs"] = 0
            st["run"] = True
        t = threading.Thread(target=_px_pf_loop, args=(pl, gen, ev))
        t.daemon = True
        t.start()
    except Exception:
        pass


def _px_pf_abort(pl):
    """播放器转向别的分片/断开时停掉后台预取（释放带宽给当前片；下次 kick 从 last+1 重试未取到的片）。"""
    if not pl:
        return
    try:
        with _PX_PF_LOCK:
            st = _PX_PF.get(pl)
            if st is None or not st.get("run"):
                return
            ev = st.get("stop")
            if ev is not None:
                ev.set()
            st["next"] = max(0, int(st.get("last") or 0) + 1)
            st["run"] = False
    except Exception:
        pass


def _px_pf_job(pl, gen, stop, idx, u, off, ln):
    """预取单片的线程：拉完整片落缓存（与其它片的预取并行）。"""
    try:
        if cancel_ok(stop):
            return
        key = (u, off, off + ln - 1)
        if _px_cache_get(key) is not None:
            return
        with _PX_INFLIGHT_LOCK:
            if key in _PX_INFLIGHT:
                return
            ev = threading.Event()
            _PX_INFLIGHT[key] = ev
        t0 = time.time()
        ok = False
        data = None
        try:
            data = _px_fetch_seg(u, off, ln, stop)
            if data is not None and len(data) == ln and not stop.is_set():
                _px_cache_put(key, data)
                ok = True
        except Exception:
            ok = False
        finally:
            with _PX_INFLIGHT_LOCK:
                _PX_INFLIGHT.pop(key, None)
            ev.set()
        if _px_should_log():
            _px_log("prefetch seg%d %.2fs bytes=%d/%d ok=%s" % (
                idx, time.time() - t0, len(data) if ok and data else 0, ln, ok))
    finally:
        try:
            with _PX_PF_LOCK:
                st = _PX_PF.get(pl)
                if st is not None and st.get("gen") == gen:
                    st["jobs"] = max(0, int(st.get("jobs") or 0) - 1)
        except Exception:
            pass


def cancel_ok(stop):
    return stop is not None and stop.is_set()


def _px_pf_loop(pl, gen, stop):
    """预取调度：在播放位置之后 AHEAD 片窗口内，最多 _PX_PF_AHEAD 片同时预取（每片 9 路）。
    这样 CDN 总吞吐 ≈ 27 路并发；C9 实测 3 片×6 路时 4.85MB 大片仍要 18.87s(257KB/s) 拖出 8s 停顿。"""
    try:
        while True:
            spawn = []
            with _PX_PF_LOCK:
                st = _PX_PF.get(pl)
                if st is None or st.get("gen") != gen or stop.is_set():
                    return
                with _PX_SEQ_LOCK:
                    seq = list(_PX_SEQ.get(pl) or [])
                lim = min(len(seq), int(st["last"]) + _PX_PF_AHEAD + 1)
                nxt = st["next"]
                running = int(st.get("jobs") or 0)
                while nxt < lim and running + len(spawn) < _PX_PF_AHEAD:
                    spawn.append(nxt)
                    nxt += 1
                if spawn:
                    st["next"] = nxt
                    st["jobs"] = running + len(spawn)
                if not spawn and running == 0:
                    if nxt >= lim:
                        st["run"] = False
                        return
            for i in spawn:
                if cancel_ok(stop):
                    break
                try:
                    u, off, ln = seq[i]
                except Exception:
                    continue
                if ln <= 0 or ln > _PX_CACHE_LIMIT:
                    with _PX_PF_LOCK:
                        st2 = _PX_PF.get(pl)
                        if st2 is not None and st2.get("gen") == gen:
                            st2["jobs"] = max(0, int(st2.get("jobs") or 0) - 1)
                    continue
                t = threading.Thread(target=_px_pf_job, args=(pl, gen, stop, i, u, off, ln))
                t.daemon = True
                t.start()
            time.sleep(0.12)
    except Exception:
        pass


def _px_session():
    """线程本地 requests.Session：分块/分片之间复用 TCP+TLS 连接。"""
    sess = getattr(_PX_TLS, "sess", None)
    if sess is None:
        sess = requests.Session()
        try:
            ad = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=8,
                                               max_retries=0)
            sess.mount("http://", ad)
            sess.mount("https://", ad)
        except Exception:
            pass
        _PX_TLS.sess = sess
    return sess


def _px_get_text_slow(url):
    last = None
    for _ in range(3):
        try:
            r = _px_urlopen(_PxRequest(url, headers={"User-Agent": _PX_UA}),
                            timeout=20, context=_PX_SSL)
            try:
                return r.read().decode("utf-8", "ignore")
            finally:
                try:
                    r.close()
                except Exception:
                    pass
        except Exception as e:
            last = e
            time.sleep(0.25)
    raise last if last is not None else Exception("playlist fetch failed")


def _px_get_text(url):
    """清单获取：优先单连接 gzip 全文（lf1 实测原文 323KB→压缩 81KB，2.1~2.3s，
    比 26 路分段并行 5.8~9.4s 稳得多）；不支持/失败再退回 32KB 分段并行 Range。"""
    try:
        r = _px_session().get(url, headers={"User-Agent": _PX_UA,
                                            "Accept-Encoding": "gzip, deflate"},
                              timeout=(6, 10), verify=False)
        try:
            if r.status_code == 200 and r.content and len(r.content) > 100:
                t0 = r.content.decode("utf-8", "ignore")
                if t0.lstrip().startswith("#EXTM3U"):
                    return t0
        finally:
            try:
                r.close()
            except Exception:
                pass
    except Exception:
        pass
    try:
        r = _px_session().get(url, headers={"User-Agent": _PX_UA,
                                            "Range": "bytes=0-32767"},
                              timeout=(6, 15), verify=False)
        try:
            st = r.status_code
            head = r.content
            cr = r.headers.get("Content-Range") or ""
        finally:
            try:
                r.close()
            except Exception:
                pass
        if st == 200:
            return head.decode("utf-8", "ignore")
        total = 0
        if st == 206 and "/" in cr:
            try:
                total = int(cr.rsplit("/", 1)[1])
            except Exception:
                total = 0
        if st == 206 and total > len(head):
            cancel = threading.Event()
            parts = [head]
            futs = []
            s = len(head)
            while s < total:
                e = min(total - 1, s + 32767)
                futs.append((s, e, _px_pool().submit(_px_get_chunk, url, s, e, cancel)))
                s = e + 1
            for a, b, f in futs:
                d = f.result()
                if not d or len(d) != b - a + 1:
                    raise Exception("playlist chunk short")
                parts.append(d)
            return b"".join(parts).decode("utf-8", "ignore")
        return head.decode("utf-8", "ignore")
    except Exception:
        return _px_get_text_slow(url)


def _px_fetch_full(url):
    last = None
    for _ in range(3):
        try:
            r = _px_urlopen(_PxRequest(url, headers={"User-Agent": _PX_UA}),
                            timeout=25, context=_PX_SSL)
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
    return None


def _px_get_chunk(url, s, e, cancel):
    """用一条 Range 请求取 [s, e] 字节，3 次重试；cancel 用于播放器断开后尽快停手。
    线程本地 requests.Session：分块/分片之间复用 TCP+TLS（单连接 60~80KB/s，
    每次重新握手会白丢 0.5~1s，必须复用）。"""
    need = e - s + 1
    last = None
    for _ in range(3):
        if cancel.is_set():
            raise Exception("cancelled")
        try:
            r = _px_session().get(url, headers={"User-Agent": _PX_UA,
                                                "Range": "bytes=%d-%d" % (s, e)},
                                  stream=True, timeout=(6, 25), verify=False)
            try:
                st = r.status_code
                buf = bytearray()
                for b in r.iter_content(65536):
                    if cancel.is_set():
                        raise Exception("cancelled")
                    if b:
                        buf.extend(b)
                        if st == 200 and len(buf) > e:
                            break        # 上游忽略 Range 时不必读完整文件
            finally:
                try:
                    r.close()
                except Exception:
                    pass
            if st == 206 and len(buf) == need:
                return bytes(buf)
            if st == 200 and len(buf) > e:
                return bytes(buf[s:e + 1])
            last = Exception("chunk short: %d!=%d" % (len(buf), need))
        except Exception as ex:
            last = ex
        time.sleep(0.25)
    raise last if last is not None else Exception("chunk fetch failed")


def _px_range_of(hdr, total):
    """解析播放器 Range 头 → (start, end, is_partial)，越界自动夹紧。"""
    hdr = str(hdr or "").strip()
    if total <= 0:
        return 0, 0, False
    if hdr.lower().startswith("bytes="):
        v = hdr[6:].split(",")[0].strip()
        try:
            if "-" in v:
                a, b = v.split("-", 1)
                if a == "":
                    n = int(b)
                    a = max(0, total - n)
                    b = total - 1
                else:
                    a = int(a)
                    b = int(b) if b != "" else total - 1
                a = max(0, min(a, total - 1))
                b = max(a, min(b, total - 1))
                return a, b, True
        except Exception:
            pass
    return 0, total - 1, False


def _px_url(u, pl="", idx=-1):
    port = _px_start()
    if not port:
        return u
    path = "/a.m3u8" if idx < 0 else "/s"
    q = "u=" + _px_b64e(u)
    if pl:
        q += "&p=" + _px_b64e(pl) + "&i=" + str(max(0, idx))
    return "http://127.0.0.1:%d%s?%s" % (port, path, q)


def _px_rewrite(txt, base, pl):
    """改写 m3u8 里的分片/URI 为本地代理地址；记录每片 (url, 起始偏移, 长度) 供 /s 流式取片。
    #EXT-X-BYTERANGE 原样保留（播放器仍按它发 Range 请求）。"""
    out = []
    metas = []
    br = None
    last_end = 0
    for line in txt.replace("\r\n", "\n").split("\n"):
        st = line.strip()
        if not st:
            out.append("")
            continue
        if st.startswith("#"):
            if st.startswith("#EXT-X-BYTERANGE:"):
                v = st.split(":", 1)[1].strip()
                try:
                    if "@" in v:
                        ln, off = v.split("@", 1)
                        br = (int(ln), int(off))
                    else:
                        br = (int(v), last_end)
                except Exception:
                    br = None
            elif 'URI="' in st:
                try:
                    st = _px_re.sub(r'URI="([^"]+)"', lambda m: 'URI="%s"' % _px_url(
                        urljoin(base, m.group(1)), pl, -1), st)
                except Exception:
                    pass
            out.append(st)
            continue
        try:
            u = urljoin(base, st)
            i = len(metas)
            if br:
                off, ln = br[1], br[0]
                last_end = off + ln
                metas.append((u, off, ln))
            else:
                metas.append((u, 0, 0))
            br = None
            out.append(_px_url(u, pl, i))
        except Exception:
            out.append(st)
    with _PX_SEQ_LOCK:
        _PX_SEQ[pl] = metas
    return "\n".join(out), metas


def _px_handler():
    class _H(_PxBHR):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            self._do(False)

        def do_HEAD(self):
            self._do(True)

        def _begin(self, status, ctype, length, extra=None):
            try:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Connection", "close")
                for k, v in (extra or []):
                    self.send_header(k, v)
                self.end_headers()
            except Exception:
                pass

        def _do(self, head_only):
            from urllib.parse import urlparse, parse_qs
            self.close_connection = True
            try:
                pr = urlparse(self.path)
                q = parse_qs(pr.query)
                if not q.get("u"):
                    body = b"dongpiandi accel proxy"
                    self._begin(200, "text/plain", len(body))
                    if not head_only:
                        self.wfile.write(body)
                    return
                u = _px_b64d(q["u"][0])
                if pr.path.startswith("/d.m3u8"):
                    # 直链清单中转：只补绝对地址 + 发 HLS 类型（解决 URL 路径无 .m3u8 后缀被当普通文件的问题）
                    _t0 = time.time()
                    txt = ""
                    _hitpl = _PX_PL_CACHE.get(u)
                    if _hitpl and time.time() - _hitpl[0] < _PX_PL_TTL:
                        txt = _hitpl[1]
                    if not txt:
                        try:
                            txt = _px_get_text(u)
                        except Exception:
                            txt = ""
                        if txt.lstrip().startswith("#EXTM3U"):
                            if len(_PX_PL_CACHE) > 8:
                                _PX_PL_CACHE.clear()
                            _PX_PL_CACHE[u] = (time.time(), txt)
                    if txt.lstrip().startswith("#EXTM3U"):
                        body = _px_relay_playlist(txt, u).encode("utf-8")
                        ctype = _PX_CT
                    else:
                        body = txt.encode("utf-8")
                        ctype = "text/plain; charset=utf-8"
                    self._begin(200, ctype, len(body))
                    if not head_only:
                        self.wfile.write(body)
                    if _px_should_log():
                        _px_log("relay %.2fs bytes=%d" % (time.time() - _t0, len(body)))
                    return
                if pr.path.startswith("/a.m3u8"):
                    _t0 = time.time()
                    txt = ""
                    _hitpl = _PX_PL_CACHE.get(u)
                    if _hitpl and time.time() - _hitpl[0] < _PX_PL_TTL:
                        txt = _hitpl[1]
                    if not txt:
                        txt = _px_get_text(u)
                        if txt.lstrip().startswith("#EXTM3U"):
                            if len(_PX_PL_CACHE) > 8:
                                _PX_PL_CACHE.clear()
                            _PX_PL_CACHE[u] = (time.time(), txt)
                    if txt.lstrip().startswith("#EXTM3U"):
                        new_txt, _m = _px_rewrite(txt, u, u)
                        body = new_txt.encode("utf-8")
                        ctype = _PX_CT
                    else:
                        body = txt.encode("utf-8")
                        ctype = "text/plain; charset=utf-8"
                    self._begin(200, ctype, len(body))
                    if not head_only:
                        self.wfile.write(body)
                    if _px_should_log():
                        _px_log("playlist %.2fs bytes=%d segs=%d" % (
                            time.time() - _t0, len(body), len(_PX_SEQ.get(u) or [])))
                    return
                pl = _px_b64d(q["p"][0]) if q.get("p") else ""
                idx = int(q["i"][0]) if q.get("i") else -1
                meta = None
                if pl and idx >= 0:
                    with _PX_SEQ_LOCK:
                        seq = list(_PX_SEQ.get(pl) or [])
                    if idx < len(seq):
                        meta = seq[idx]
                self._serve_seg(u, meta, head_only, idx, pl)
            except Exception as e:
                if _px_should_log():
                    _px_log("err %s" % str(e)[:120])
                try:
                    body = ("proxy error: %s" % e).encode("utf-8")
                    self._begin(502, "text/plain", len(body))
                    if not head_only:
                        self.wfile.write(body)
                except Exception:
                    pass

        def _serve_seg(self, u, meta, head_only, idx=-1, pl=""):
            _t0 = time.time()
            _rng = self.headers.get("Range") or ""
            if meta and meta[2] > 0:
                off, ln = meta[1], meta[2]
                total = off + ln
            else:
                # 没有清单元信息（极少见）：整片拉回再切，保证可用
                full = _px_fetch_full(u)
                if not full:
                    raise Exception("upstream fetch failed")
                total = len(full)
                ra, rb, partial = _px_range_of(self.headers.get("Range"), total)
                part = full[ra:rb + 1]
                if partial:
                    self._begin(206, "video/mp2t", len(part),
                                [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
                else:
                    self._begin(200, "video/mp2t", len(part))
                if not head_only:
                    self.wfile.write(part)
                if _px_should_log():
                    _px_log("seg%d(no-meta) rng=%s %.2fs bytes=%d" % (
                        idx, _rng[:28], time.time() - _t0, len(part)))
                return

            ra, rb, partial = _px_range_of(self.headers.get("Range"), total)
            length = rb - ra + 1
            if head_only:
                if partial:
                    self._begin(206, "video/mp2t", length,
                                [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
                else:
                    self._begin(200, "video/mp2t", length)
                return

            key = (u, ra, rb)

            def _emit_cache(data, tag):
                if partial:
                    self._begin(206, "video/mp2t", len(data),
                                [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
                else:
                    self._begin(200, "video/mp2t", len(data))
                self.wfile.write(data)
                if _px_should_log():
                    _px_log("seg%d %s %.3fs bytes=%d" % (idx, tag, time.time() - _t0, len(data)))
                # 该片已交付：现在才起后面几片的预取（不抢当前片带宽）
                _px_pf_kick(pl, idx)

            # 1) 已完成缓存（预取或上次播过）：内存秒发，并续上下一片预取
            cached = _px_cache_get(key)
            if cached is not None:
                _emit_cache(cached, "cache-hit")
                return
            # 2) 后台正在预取同一片：等它（最多 25s），期间别中止它
            with _PX_INFLIGHT_LOCK:
                ev = _PX_INFLIGHT.get(key)
            if ev is not None:
                ev.wait(25.0)
                cached = _px_cache_get(key)
                if cached is not None:
                    _emit_cache(cached, "pf-hit")
                    return
            # 3) 直接流式取当前片：先停掉可能在拉后续片的预取，避免抢带宽
            _px_pf_abort(pl)

            cancel = threading.Event()
            # 首块到手再发响应头：失败时还能干净回 502 让播放器重试；首块取小一点
            first_e = min(rb, ra + _PX_FIRST - 1)
            first = _px_get_chunk(u, ra, first_e, cancel)
            _tf = time.time() - _t0
            if partial:
                self._begin(206, "video/mp2t", length,
                            [("Content-Range", "bytes %d-%d/%d" % (ra, rb, total))])
            else:
                self._begin(200, "video/mp2t", length)

            from collections import deque
            pending = deque()
            nxt = first_e + 1

            def _fill():
                nonlocal nxt
                while len(pending) < _PX_CONC and nxt <= rb:
                    e = min(rb, nxt + _PX_CHUNK - 1)
                    pending.append((nxt, e, _px_pool().submit(
                        _px_get_chunk, u, nxt, e, cancel)))
                    nxt = e + 1

            _fill()
            buf = bytearray(first) if length <= _PX_CACHE_LIMIT else None
            ok = True
            try:
                self.wfile.write(first)
                while pending:
                    s, e, fut = pending.popleft()
                    try:
                        data = fut.result()
                    except Exception:
                        ok = False
                        break
                    if not data or len(data) != e - s + 1:
                        ok = False
                        break
                    self.wfile.write(data)
                    if buf is not None:
                        buf.extend(data)
                    _fill()
            except Exception:
                ok = False
            finally:
                if not ok:
                    cancel.set()
            if ok and buf is not None and len(buf) == length:
                _px_cache_put(key, bytes(buf))
            if ok:
                # 只在整片下发完后才起后面预取。反例（2026-12-15 手机实测）：首块一发就预取
                # 会和当前片抢带宽，当前片 10.76s 只回了 256KB，壳 20s 超时把线路换走。
                _px_pf_kick(pl, idx)
            if _px_should_log():
                _px_log("seg%d rng=%s:%s dur=%.2fs first=%.2fs bytes=%d/%d ok=%s" % (
                    idx, ra, rb, time.time() - _t0, _tf, len(buf) if buf is not None else 0,
                    length, ok))

    return _H


def _px_start():
    global _PX_PORT
    if _PX_PORT:
        return _PX_PORT
    with _PX_LOCK:
        if _PX_PORT:
            return _PX_PORT
        try:
            srv = _px_ss.ThreadingTCPServer(("127.0.0.1", 0), _px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PX_PORT = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever)
            t.daemon = True
            t.start()
        except Exception:
            _PX_PORT = 0
    return _PX_PORT


def _px_relay_playlist(txt, base):
    """直连清单中转：只把相对分片地址补成绝对地址（分片仍由播放器直连源站，不绕代理）。"""
    out = []
    for line in txt.replace("\r\n", "\n").split("\n"):
        st = line.strip()
        if not st:
            out.append("")
            continue
        if st.startswith("#"):
            if 'URI="' in st:
                try:
                    st = _px_re.sub(r'URI="([^"]+)"', lambda m: 'URI="%s"' % urljoin(base, m.group(1)), st)
                except Exception:
                    pass
            out.append(st)
        else:
            try:
                out.append(urljoin(base, st))
            except Exception:
                out.append(st)
    return "\n".join(out)


def _px_relay_url(u):
    port = _px_start()
    if not port:
        return u
    return "http://127.0.0.1:%d/d.m3u8?u=%s" % (port, _px_b64e(u))


def _px_wrap_url(url, kind=""):
    """1) wikjdd.cn 的 m3u8 走 /a.m3u8 本地并行分块加速代理（/s 分片流式回传 + 预取）。
    2) 其它直链 m3u8 若路径不带 .m3u8 后缀（如 auth_key=xxx.m3u8 藏在 query）→ /d.m3u8 本地中转清单：
       播放器按 URL 后缀识别 HLS，无后缀会当普通文件解析（ExtractorException/3003），
       本代理只补绝对地址、分片仍直连源站（110.42 实测 2.6MB/s，不额外加跳）。"""
    try:
        if not url.startswith("http"):
            return url
        path = url.split("?", 1)[0].lower()
        host = url.split("://", 1)[1].split("/", 1)[0].lower()
        if any(h in host for h in _PX_HOSTS) and path.endswith(".m3u8"):
            return _px_url(url, "", -1)
        if not path.endswith(".m3u8"):
            k = str(kind or "").lower()
            if k.startswith("m3u8") or "m3u8" in url.lower():
                return _px_relay_url(url)
        return url
    except Exception:
        return url


_MEDIA_BAD_TOKENS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".svg", ".ico",
                     ".image", ".html", ".htm", ".txt", ".json")
_MEDIA_BAD_KINDS = ("image", "img", "jpg", "jpeg", "png", "webp", "poster", "cover", "pic", "photo", "thumb")


def _media_ok(url, kind=""):
    """真实播放地址校验：拒绝图片/封面/网页等伪装成线路的兜底地址。
    2026-12-15 手机实测：resolve-line 上游 500（internal_error）时，兜底线路返回 byteimg 的封面
    （...jpg~tplv-...-image.image），播放器把图片当视频拉流必黑屏；兜底只收真流地址。"""
    u = str(url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return False
    path = u.split("?", 1)[0].split("#", 1)[0].lower()
    if any(t in path for t in _MEDIA_BAD_TOKENS):
        return False
    k = str(kind or "").lower()
    if any(t in k for t in _MEDIA_BAD_KINDS):
        return False
    return True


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


# 2026-12-15：本源全部线路都是 HEVC（专享4K-Y / 4K官方C 均为 stream_type 0x24），
# 换线保护找不到非 HEVC 线路；且 4K官方C 是伪 PNG 分片探不出 codec（按放行处理），
# 结果手机能硬解 HEVC 却把用户选中的「专享4K-Y」误切成「4K官方C」（手机 logcat 实证 msg）。
# 因此本源不安装 HEVC 换线保护。若将来出现 AVC 线路确需启用，再改回本函数调用。
# _hx_install_guard()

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
