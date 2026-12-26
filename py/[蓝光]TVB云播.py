# -*- coding: utf-8 -*-
# QQ群：807916734 @Easy
# TVB云播(com.hktvyb.app) -> dr_py / TVBox Python 爬虫源
# 协议: Getapp 方案(MacCMS v10 + /api/vod/ 前缀), 写作风格对齐 getapp3.4.6.py
# 实测结论(2026-09-17, host=app.tuxianimg.com):
#   - 全部接口形如 http://<host>/api/vod/<endpoint>, 请求方式 POST(form-urlencoded)
#   - 成功响应 {"code":0,"msg":"","data":"<AES-128-CBC base64>"}, key == iv == data_key(16字节)
#   - 签名: app-api-verify-time + app-api-verify-sign(=AES(time)); init 免签, 其余接口带签
#   - 首页: init -> type_list[{type_id,type_name,type_extend,recommend_list,filter_type_list}]
#           顶层另有 recommend_list(热门) 与 banner_list
#   - 分类: typeFilterVodList(area/year/type_id/page/sort/lang/class) -> recommend_list
#   - 搜索: searchList(keywords/type_id/page) -> search_list
#   - 详情: vodDetail(vod_id) -> vod + player_source_list + vod_play_url_list[{player_code,urls:[{episode_index,name,url}]}]
#   - 播放: urls[].url 为空时用 vodParse(vod_id+player_source_id+episode_index+scene=0) 换 play_url(带 trial 试看限制)
# 使用前提(重要):
#   1) host/key 默认取下方类常量; 亦可在配置软链参数覆盖: host/域名、datakey/数据密钥、ua/用户代理、版本
#   2) 仅保留后缀名是 /api/vod/ 的接口代码, 其余(verify/OCR/登录/VIP)一律不引入
import sys
import re
import json
import os
import tempfile
import threading
import time
import base64
import hashlib
from urllib.parse import quote

sys.path.append('..')

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad, unpad
except Exception:
    from Cryptodome.Cipher import AES
    from Cryptodome.Util.Padding import pad, unpad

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
            elif isinstance(data, str):
                data = data.encode('utf-8')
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

PLAY_LINE_ORDER = [
    "4K", "至臻", "臻影", "鲸宝", "爱壹帆", "玫瑰", "咖啡4K", "蓝光", "超清", "1080", "2K", "HD", "高清", "VIP", "精品", "极速", "标清", "流畅",
]

def _clean_line_name(name):
    if not name: return ""
    clean = re.sub(r'[【\[\(（].*?[】\]）)]', '', str(name))
    clean = re.sub(r'\(\d+\)$', '', clean)
    clean = re.sub(r'\s*(?:HD|VIP|备用|推荐|极速|高清|标清|蓝光|超清|试看|抢先|预告|新版|旧版)\s*$', '', clean, flags=re.I)
    return re.sub(r'\s+', ' ', clean).strip()

def _line_rank(name, play_order=PLAY_LINE_ORDER):
    clean = _clean_line_name(name)
    if not clean: return 9999
    low = clean.lower()
    for i, kw in enumerate(play_order):
        kl = kw.lower()
        if low == kl or low.startswith(kl) or kl in low:
            return i
    up = clean.upper()
    if any(x in clean for x in ('至臻', '臻影', '鲸宝', '爱壹帆')): return 100
    if '4K' in up or '4k' in clean: return 200
    if '蓝光' in clean: return 250
    if '2K' in up or '2k' in clean: return 300
    if any(x in clean for x in ('1080', '超清', 'UHD')): return 350
    if any(x in up for x in ('HD', 'VIP')) or any(x in clean for x in ('高清', '精品', '极速', '金牌')): return 400
    if '☆' in clean: return 500
    if '自营' in clean: return 600
    if any(x in clean for x in ('标清', '流畅', '普清')): return 700
    return 4000

try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



# ── 请求节流（2026-11-27 实测）────────────────────────────────────────
# app.tuxianimg.com 对同 IP 的 QPS 限制非常严：单次 POST /api/vod/init 能正常
# 返回 111KB 加密配置，紧接的第二次请求就直接 ConnectionReset（RemoteDisconnected），
# 且封禁会持续数十分钟（期间连 init 都断连，只能等）。
# 因此所有请求串行化并保底 1.2s 间隔，失败按 1.5s/3s 退避重试。
_MIN_GAP = 1.2
_last_req = {'t': 0.0}


def _throttle():
    dt = time.time() - _last_req['t']
    if dt < _MIN_GAP:
        time.sleep(_MIN_GAP - dt)
    _last_req['t'] = time.time()


class Spider(Spider):
    # 播放缓存/预取(init 里实例化; 类级默认 None 防未 init 时属性缺失)
    _pc = None
    _seq = None
    title = "TVB云播"
    lang = "zh"
    searchable = 2
    filterable = 1
    quickSearch = 1

    # ---- 配置 ----
    xurl = "http://app.tuxianimg.com"
    key = "MickwrKuMickwrKu"
    iv = "MickwrKuMickwrKu"
    api_path_prefix = "/api/vod"

    def __init__(self):
        self.header = {
            "User-Agent": "okhttp/4.9.3",
            "App-Os-Type": "android",
            "App-Version-Code": "585",
            "Accept-Encoding": "gzip",
            "Connection": "Keep-Alive",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        }
        self.init_data = {}

    def getName(self):
        return self.title

    # ---------------- 工具 ----------------
    def _norm16(self, s):
        b = s.encode("utf-8")
        if len(b) < 16:
            return b.ljust(16, b"\x00")
        return b[:16]

    def decrypt(self, encrypted_b64):
        key_bytes = self._norm16(self.key)
        iv_bytes = self._norm16(self.iv)
        encrypted = base64.b64decode(encrypted_b64)
        cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
        decrypted = cipher.decrypt(encrypted)
        pad = decrypted[-1] if decrypted else 0
        if 0 < pad <= 16 and decrypted[-pad:] == bytes([pad]) * pad:
            decrypted = decrypted[:-pad]
        # 站点返回体可能是 AES(明文) 或 AES(gzip(明文))，两种都兼容
        if decrypted[:2] == b"\x1f\x8b":
            try:
                import gzip as _gz
                decrypted = _gz.decompress(decrypted)
            except Exception:
                pass
        return decrypted.decode("utf-8", "replace")

    def encrypt(self, text):
        key_bytes = self._norm16(self.key)
        iv_bytes = self._norm16(self.iv)
        cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
        ct = cipher.encrypt(pad(text.encode("utf-8"), AES.block_size))
        return base64.b64encode(ct).decode("utf-8")

    def _generate_api_sign(self, timestamp):
        if not self.key:
            return ""
        key_bytes = self._norm16(self.key)
        iv_bytes = self._norm16(self.iv)
        try:
            cipher = AES.new(key_bytes, AES.MODE_CBC, iv_bytes)
            return base64.b64encode(
                cipher.encrypt(pad(str(timestamp).encode("utf-8"), AES.block_size))
            ).decode("utf-8")
        except Exception:
            return ""

    def _build_api_url(self, endpoint):
        prefix = self.api_path_prefix.strip()
        if not prefix.startswith("/"):
            prefix = "/" + prefix
        if prefix.endswith("/"):
            prefix = prefix.rstrip("/")
        return f"{self.xurl}{prefix}/{endpoint}"

    def _fix_image_url(self, pic):
        if not pic:
            return ""
        if pic.startswith(("http://", "https://")):
            return pic
        if pic.startswith("/"):
            return self.xurl + pic
        return self.xurl + "/" + pic

    def _add_sign_headers(self, headers):
        ts = str(int(time.time()))
        sign = self._generate_api_sign(ts)
        if sign:
            headers["app-api-verify-time"] = ts
            headers["app-api-verify-sign"] = sign
        return headers

    def _resp_json(self, resp):
        """解析响应 JSON：托管层若未自动解压 gzip，则手动 gunzip 后再解析。

        实测某些壳(urllib 兜底)把 gzip 原样返回 → resp.json() 直接 JSONDecodeError，
        而接口本身 200 正常，属于环境差异，这里统一兜住。
        """
        try:
            return resp.json()
        except Exception:
            raw = getattr(resp, "content", b"") or b""
            if isinstance(raw, str):
                raw = raw.encode("utf-8", "ignore")
            if raw[:2] == b"\x1f\x8b":
                try:
                    import gzip as _gz
                    raw = _gz.decompress(raw)
                except Exception:
                    pass
            return json.loads(raw.decode("utf-8", "replace"))

    def _post_raw(self, endpoint, data=None, signed=True, retry=2, timeout=15):
        """统一请求：节流 + 退避重试。

        ★ 必须重试：本站按 IP 限流，偶发一次 RST 很常见，直接放弃就会「首页无数据」。
        """
        url = self._build_api_url(endpoint)
        last = ''
        for i in range(retry + 1):
            _throttle()
            try:
                if isinstance(data, str):
                    data = data.encode('utf-8')
                headers = (self._add_sign_headers(self.header.copy()) if signed
                           else self.header.copy())
                resp = self.post(url, headers=headers, data=data or {}, timeout=timeout)
                if resp.status_code != 200:
                    last = 'HTTP %s' % resp.status_code
                else:
                    j = self._resp_json(resp)
                    if not isinstance(j, dict) or j.get("code") != 0:
                        last = 'code=%s' % (j.get("code") if isinstance(j, dict) else '?')
                    else:
                        enc = j.get("data")
                        if not enc:
                            return j
                        return json.loads(self.decrypt(enc))
            except Exception as e:
                last = '%s: %s' % (type(e).__name__, e)
            if i < retry:
                time.sleep(1.5 * (i + 1))     # 1.5s / 3s 退避
        print(f"TVB请求失败 [{endpoint}]: {last}")
        return None

    def _post(self, endpoint, data=None, retry=2, timeout=15):
        return self._post_raw(endpoint, data, signed=True, retry=retry, timeout=timeout)

    def _post_no_sign(self, endpoint, data=None, retry=3):
        return self._post_raw(endpoint, data, signed=False, retry=retry)

    # ---------------- init ----------------
    def init(self, extend=""):
        if extend:
            try:
                ext = json.loads(extend.strip())
            except Exception:
                ext = {}
            host = ext.get("host") or ext.get("域名")
            if host:
                self.xurl = host.rstrip("/")
            key = ext.get("datakey") or ext.get("数据密钥")
            if key:
                self.key = key
                self.iv = key

        # ★ 懒加载：原来这里直接 POST init 取配置（实测 2.2s），而 TVBox 启动会对每个源
        #   跑 init。改为首次用到时才取（_ensure_init）。
        self.init_data = {}
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None

    def _ensure_init(self):
        """首次用到 init 数据前才 POST（幂等）。

        ★ 失败后 30s 内不再重试：本站按 IP 封禁，连环重试只会把封禁时间拖得更长。
        """
        if self.init_data:
            return self.init_data
        if time.time() - getattr(self, '_init_fail_at', 0) < 30:
            return self.init_data
        data = self._post_no_sign("init", {})
        if data:
            self.init_data = data
        else:
            self._init_fail_at = time.time()
        return self.init_data

    # ---------------- 首页 ----------------
    def homeContent(self, filter):
        if not self.init_data:
            self._ensure_init()
        data = self.init_data or {}
        result = {"class": [], "filters": {}}

        for t in data.get("type_list") or []:
            tname = t.get("type_name", "")
            if tname in ("全部", "QQ", "juo.one") or "企鹅群" in tname:
                continue
            tid = str(t.get("type_id"))
            result["class"].append({"type_id": tid, "type_name": tname})

            filter_items = []
            for f in t.get("filter_type_list") or []:
                fname = f.get("name")
                values = f.get("list") or []
                if not values:
                    continue
                filter_items.append({
                    "key": fname,
                    "name": {"class": "类型", "area": "地区", "lang": "语言", "year": "年份", "sort": "排序"}.get(fname, fname),
                    "value": [{"n": str(v), "v": str(v)} for v in values],
                })
            if not any(f.get("key") == "sort" for f in filter_items):
                filter_items.append({"key": "sort", "name": "排序", "value": [
                    {"n": "最新", "v": "最新"}, {"n": "最热", "v": "最热"}, {"n": "最赞", "v": "最赞"}]})
            if filter_items:
                result["filters"][tid] = filter_items

        return result

    def homeVideoContent(self):
        if not self.init_data:
            self._ensure_init()
        data = self.init_data or {}
        videos = []
        seen = set()

        def add(v):
            vid = v.get("vod_id")
            if not vid or vid in seen:
                return
            seen.add(vid)
            videos.append({
                "vod_id": vid,
                "vod_name": v.get("vod_name", ""),
                "vod_pic": self._fix_image_url(v.get("vod_pic", "")),
                "vod_remarks": v.get("vod_remarks", ""),
            })

        for item in data.get("banner_list") or []:
            add(item)
        for item in data.get("recommend_list") or []:
            add(item)
        for t in data.get("type_list") or []:
            for item in t.get("recommend_list") or []:
                add(item)
        return {"list": videos}

    def homeVod(self):
        try:
            return self.homeVideoContent()
        except Exception:
            return {"list": []}

    # ---------------- 分类 ----------------
    def categoryContent(self, cid, pg, filter, ext):
        body = {
            "area": ext.get("area", "全部"),
            "year": ext.get("year", "全部"),
            "type_id": cid,
            "page": str(pg),
            "sort": ext.get("sort", "最新"),
            "lang": ext.get("lang", "全部"),
            "class": ext.get("class", "全部"),
        }
        data = self._post("typeFilterVodList", body)
        if not data:
            return {"list": [], "page": pg, "pagecount": 9999, "limit": 90, "total": 999999}

        videos = []
        for item in data.get("recommend_list") or []:
            videos.append({
                "vod_id": item.get("vod_id"),
                "vod_name": item.get("vod_name", ""),
                "vod_pic": self._fix_image_url(item.get("vod_pic", "")),
                "vod_remarks": item.get("vod_remarks", ""),
            })
        total = data.get("total") or 0
        return {"list": videos, "page": pg, "pagecount": 9999, "limit": 90, "total": total or 999999}

    # ---------------- 搜索 ----------------
    def searchContent(self, key, quick, pg=1):
        videos = []
        payload = {"keywords": key, "type_id": "0", "page": str(pg)}
        data = self._post("searchList", payload)
        if data:
            for i in data.get("search_list") or []:
                videos.append({
                    "vod_id": i.get("vod_id"),
                    "vod_name": i.get("vod_name", ""),
                    "vod_pic": self._fix_image_url(i.get("vod_pic", "")),
                    "vod_remarks": (f"{i.get('vod_year', '')} {i.get('vod_class', '')}").strip(),
                })
        return {"list": videos, "page": pg, "pagecount": 9999, "limit": 90, "total": 999999}

    # ---------------- 详情 ----------------
    def detailContent(self, ids):
        did = ids[0] if isinstance(ids, list) else ids
        body = {"vod_id": did}
        data = self._post("vodDetail", body)
        if not data:
            return {"list": []}

        vod = data.get("vod") or {}
        player_info_map = {}
        for p in data.get("player_source_list") or []:
            player_info_map[p.get("player_code")] = p

        vod_play_url_list = data.get("vod_play_url_list") or []

        play_from = []
        play_url = []
        name_count = {}

        for itt in vod_play_url_list:
            player_code = itt.get("player_code", "")
            pinfo = player_info_map.get(player_code, {})
            player_name = pinfo.get("player_name") or player_code

            if any(kw in player_name for kw in ("防走丢", "群", "防失群", "官网")):
                player_name = f"线路{len(name_count) + 1}"

            cnt = name_count.get(player_name, 0) + 1
            name_count[player_name] = cnt
            if cnt > 1:
                player_name = f"{player_name}{cnt}"

            play_from.append(player_name)

            kurls = []
            for idx, it in enumerate(itt.get("urls") or []):
                parse_api = (it.get("parse_api_url") or "").replace(it.get("url") or "", "") or pinfo.get("parse_api") or ""
                play_data = {
                    "url": it.get("url", ""),
                    "parse_api": parse_api,
                    "token": it.get("token", ""),
                    "vod_id": did,
                    "player_source_id": pinfo.get("id", ""),
                    "episode_index": it.get("episode_index") if it.get("episode_index") is not None else idx,
                    "parse_type": str(pinfo.get("player_parse_type", "1")),
                    "user_agent": pinfo.get("user_agent", ""),
                    "headers": pinfo.get("headers") or {},
                }
                kurls.append(f"{it.get('name', '')}${base64.b64encode(json.dumps(play_data, ensure_ascii=False).encode()).decode()}")
            if kurls:
                play_url.append("#".join(kurls))

        paired = sorted(zip(play_from, play_url), key=lambda item: _line_rank(item[0], PLAY_LINE_ORDER))
        if paired:
            play_from, play_url = [x[0] for x in paired], [x[1] for x in paired]

            # 集序链: 各线路预取首集的下一集(剥掉 "集名$" 前缀, 与播放时传入的纯 id 对齐)
            if self._seq is not None:
                for _ln, _pu in zip(play_from, play_url):
                    _chain = [x.split('$', 1)[1] if '$' in x else x
                              for x in _pu.split('#') if x]
                    if _chain:
                        self._seq.add_chain(_ln, _chain)
                        self._seq.schedule_next(self._pc_resolve, _ln, _chain[0])

        return {"list": [{
            "vod_id": did,
            "vod_name": vod.get("vod_name", ""),
            "vod_pic": self._fix_image_url(vod.get("vod_pic", "")),
            "vod_actor": str(vod.get("vod_actor", "")).replace("演员", ""),
            "vod_director": str(vod.get("vod_director", "")).replace("导演", ""),
            "vod_content": vod.get("vod_content", ""),
            "vod_remarks": vod.get("vod_remarks", ""),
            "vod_year": f"{vod['vod_year']}年" if vod.get("vod_year") else "",
            "vod_area": vod.get("vod_area", ""),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }]}

    # ---------------- 播放 ----------------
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
            play_data = json.loads(base64.b64decode(id.encode()).decode())
        except Exception:
            return {"parse": 0, "url": id, "header": {}}

        h = {"User-Agent": play_data.get("user_agent") or "okhttp/4.9.3"}
        pd_headers = play_data.get("headers") or {}
        if isinstance(pd_headers, dict):
            for k, v in pd_headers.items():
                if not v:
                    continue
                if k.lower() == "user-agent" and not play_data.get("user_agent"):
                    h["User-Agent"] = v
                elif k.lower() == "referer":
                    if "Referer" not in h:
                        h["Referer"] = v
                else:
                    h[k] = v

        url = play_data.get("url", "")
        parse_api = play_data.get("parse_api", "")
        token = play_data.get("token", "")
        parse_type = play_data.get("parse_type", "1")
        vod_id = play_data.get("vod_id", "")
        player_source_id = play_data.get("player_source_id", "")
        episode_index = play_data.get("episode_index", 0)

        try:
            # 1) 外置解析
            if parse_api and "url=" in parse_api and parse_api.startswith("http"):
                try:
                    resp = self.get(parse_api + url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10).json()
                    play = resp.get("url")
                    if not play and isinstance(resp.get("data"), dict):
                        play = resp["data"].get("url")
                    if play:
                        return {"parse": 0, "url": play, "header": h}
                except Exception:
                    pass
                return {"parse": 1, "url": parse_api, "header": h}

            # 2) 自带解析器 vodParse
            if parse_api and url:
                body = f"parse_api={quote(parse_api)}&url={quote(self.encrypt(url))}&player_parse_type={parse_type}&token={token}&scene=0"
                resp = self._post("vodParse", body, retry=0, timeout=8)   # 播放路径不再 3×15s 重试
                if resp:
                    parsejson = resp
                    play = parsejson.get("url")
                    if not play and "json" in parsejson:
                        try:
                            play = json.loads(parsejson["json"]).get("url")
                        except Exception:
                            pass
                    if play:
                        return {"parse": 0, "url": play, "header": h}
                return {"parse": 1, "url": "", "header": h}

            # 3) url 为空, 用 vodParse 换地址
            if vod_id and not url:
                body = f"vod_id={vod_id}&player_source_id={player_source_id}&episode_index={episode_index}&scene=0"
                resp = self._post("vodParse", body, retry=0, timeout=8)   # 播放路径不再 3×15s 重试
                if not resp:
                    return {"parse": 1, "url": "", "header": h}
                trial = resp.get("trial")
                if trial and not trial.get("current_episode_allowed", False):
                    return {"parse": 1, "url": "", "header": h, "msg": "试看限制"}
                play = resp.get("play_url") or resp.get("url")
                if play:
                    return {"parse": 0, "url": play, "header": h}
                return {"parse": 1, "url": "", "header": h}

            # 4) 直链
            if url:
                return {"parse": 0, "url": url, "header": h}
            return {"parse": 1, "url": "", "header": h}
        except Exception as e:
            print(f"TVB播放失败: {e}")
            return {"parse": 1, "url": "", "header": h}

    def playerContent(self, *args, **kwargs):
        # 播放结果缓存 + 集序链预取(秒切) —— 统一走 _playcache
        _flag = str((args[0] if args else kwargs.get('flag')) or '')
        _rid = str((args[1] if len(args) > 1 else kwargs.get('id')) or '')
        # 归一化: 部分壳会把 "集名$id" 整条传进来, 剥前缀后与预取链的 id 对齐
        if '$' in _rid:
            _h, _t = _rid.rsplit('$', 1)
            if _h and len(_h) <= 40 and not any(_c in _h for _c in '/:?&='):
                _rid = _t
        _pk = (_flag, _rid)
        if self._pc is not None:
            _hit = self._pc.get(_pk)
            if _hit is not None:
                if self._seq is not None:
                    self._seq.touch(_flag, _rid)
                    self._seq.schedule_next(self._pc_resolve, _flag, _rid)
                return _hit
        _res = self._playerContent_raw(*args, **kwargs)
        if self._pc is not None and self._pc_ok(_rid, _res):
            self._pc.put(_pk, _res)
        if self._seq is not None:
            self._seq.schedule_next(self._pc_resolve, _flag, _rid)
        return _res

    def _pc_resolve(self, flag, rid):
        """预取专用: 只返回可缓存的有效结果(失败/回落地址一律不返回)"""
        try:
            _r = self._playerContent_raw(flag, rid)
        except Exception:
            _r = None
        return _r if self._pc_ok(rid, _r) else None

    def _pc_ok(self, rid, res):
        """能否入缓存: 只认真解析出的可播地址(回落/试看壳一律不入, 留待下次重试)"""
        if not isinstance(res, dict) or res.get('parse') != 0:
            return False
        _u = str(res.get('url') or '')
        return _u.startswith('http') and len(_u) > 12


    def isVideoFormat(self, url):
        return any(url.lower().endswith(fmt) for fmt in [".m3u8", ".mp4", ".avi", ".mkv", ".flv", ".ts"])

    def manualVideoCheck(self):
        pass

    def localProxy(self, params):
        if params.get("type") == "m3u8":
            return {
                "url": params.get("url", ""),
                "header": params.get("header", {}),
                "param": params.get("param", ""),
                "type": "m3u8",
            }
        return None

if __name__ == "__main__":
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

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构（对齐指南 #251/#255）：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路（总预算 3.5~4.5s），
# 把详情从接口本身的 0.1~0.6s 拖到 4~8s。现改为：
#   ① 立即按「磁盘持久化实测画质缓存（tempdir/tvb_lq_cache.json，按线路名，TTL 7 天）
#      → 静态信誉档位（zijianm3u8/fym3u8=3840、bfzym3u8=1920、ksvideo/bytedance=1280，
#      未知用名称档位/中性 1920）」排序，详情零等待；
#   ② 只把未缓存且静态档位最高的前 3 条交给 daemon 后台线程探测（2s 预算），结果回写内存与磁盘。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = os.path.join(tempfile.gettempdir(), 'tvb_lq_cache.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = time.time()
            if os.path.exists(_LQ_DISK_CACHE):
                d = json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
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
                json.dump({'items': _LQ_DISK}, f)
            os.replace(tmp, _LQ_DISK_CACHE)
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
    """越小越靠前：有实测缓存的线路优先，未缓存线路保持站点原始顺序。
    不能拿线路名猜档位重排：实测名字带 4K/VIP 的死线或需外置解析的慢线会被
    顶到首位，而站点原始顺序通常已把可用直链排在前面。未缓存统一给中性末位键，
    sorted 稳定排序即可原样保留站点顺序；后台探测回写缓存后再按实测排序。"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    return (0, 99, 1, 0.0, 0.0)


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
        todo.sort(key=lambda x: x[0])   # 按站点原始顺序探测，避免名称猜测把不可用线路顶到前面
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = time.time() + _LQ_BG_DL
            for _i, name, play in todo:
                if time.time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': time.time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        threading.Thread(target=work, daemon=True).start()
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
