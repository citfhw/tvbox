# -*- coding: utf-8 -*-
"""
影巢影视 Python Spider — 兼容 FongMi/TV (T3) 与 WebHomeTV / PeekPro (T4)
站点: https://yc.movie1080.online/

特性:
  - 基于苹果CMS标准API，全JSON数据
  - 多线路播放：直链m3u8 / 电影天堂解析 / 官源BFQ解析
  - 直链优先排序，官源垫后
  - 电影天堂 share URL 自动解析为 m3u8 直链（带重试+嗅探fallback）
  - 官源（腾讯/优酷/爱奇艺等）先BFQ解析直链，失败再交给壳子嗅探
  - 各分类有类型子分类筛选（客户端过滤，API不支持服务端筛选）
  - 详情页3次重试（解决间歇性"未找到数据"）
  - 首页推荐 + 分类浏览 + 全文搜索
  - 全链路短超时，SSL 禁验证
"""

import sys
import json
import re
import time
import base64
import threading

sys.path.append('..')

# ===== 兼容导入 =====
try:
    from base.spider import Spider
except ImportError:
    import requests as _rq
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass

    class Spider:
        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            r = _rq.get(url, headers=headers, timeout=timeout, verify=False, **kw)
            r.encoding = 'utf-8'
            return r

from urllib.parse import quote, urlencode


# ============================================================
# 常量
# ============================================================

HOST = "https://yc.movie1080.online"
API = HOST + "/api.php/provide/vod/"
UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"

# 线路显示名称映射
# 线路名 = 该线路首集播放 URL 的**真实域名**（2026-10-26 实测 120 部片的首集统计）。
#   旧表是臆测名（"电影天堂"/"4K蓝光"/"最大资源"…），与真实来源对不上：
#      dytt -> play.phimgood.com / vip.dytt-{see,tvs,kan,network}.com
#      mjzy -> mujizybf08.com   zuidam3u8 -> vN.zuidazym3u8.com
#      qq/qiyi/youku/bilibili/mgtv -> v.qq.com / iqiyi.com / youku.com / bilibili.com / mgtv.com
#   现在一律按真实域名显示（见 host_label），下表只在解析不出 URL 时兜底。
LINE_NAMES = {
    "dytt": "dytt-tvs.com",
    "mjzy": "mujizybf08.com",
    "zuidam3u8": "zuidazym3u8.com",
    "qq": "qq.com",
    "qiyi": "iqiyi.com",
    "youku": "youku.com",
    "bilibili": "bilibili.com",
    "mgtv": "mgtv.com",
    "ffzy": "ffzym3u8.com",
    "snm3u8": "snm3u8.com",
    "wjm3u8": "wjm3u8.com",
    "wolong": "wolong.com",
    "xlm3u8": "xlm3u8.com",
    "tpm3u8": "tpm3u8.com",
    "dbm3u8": "dbm3u8.com",
}

# 双段后缀（保留 3 段），其余一律保留 2 段主域
_TWO_PART_TLD = ('com.cn', 'net.cn', 'org.cn', 'gov.cn', 'edu.cn', 'co.jp', 'com.hk')


def host_label(url):
    """从播放 URL 取「域名实际名称」：剥掉 www/v/vip/play/vN 等低信息子域，保留主域。
    例：vip.dytt-see.com -> dytt-see.com ；v13.zuidazym3u8.com -> zuidazym3u8.com ；
        play.phimgood.com -> phimgood.com ；v.qq.com -> qq.com"""
    try:
        m = re.match(r'https?://([^/:?#]+)', (url or '').strip(), re.I)
        if not m:
            return ''
        host = m.group(1).lower().strip('.')
        if not host or '.' not in host:
            return ''
        parts = host.split('.')
        n = 3 if '.'.join(parts[-2:]) in _TWO_PART_TLD else 2
        if len(parts) <= n:
            return host
        return '.'.join(parts[-n:])
    except Exception:
        return ''

# 分类列表（type_id 对应苹果CMS分类ID，父分类返回0条所以用子分类）
CLASSES = [
    {"type_name": "动作片", "type_id": "21"},
    {"type_name": "喜剧片", "type_id": "22"},
    {"type_name": "科幻片", "type_id": "24"},
    {"type_name": "国产剧", "type_id": "38"},
    {"type_name": "港台剧", "type_id": "39"},
    {"type_name": "欧美剧", "type_id": "40"},
    {"type_name": "日韩剧", "type_id": "41"},
    {"type_name": "动漫", "type_id": "44"},
    {"type_name": "综艺", "type_id": "46"},
]

# 通用年份/排序筛选器
_YEAR_FILTER = {"key": "year", "name": "年份", "value": [
    {"n": "全部", "v": ""},
    {"n": "2026", "v": "2026"},
    {"n": "2025", "v": "2025"},
    {"n": "2024", "v": "2024"},
    {"n": "2023", "v": "2023"},
    {"n": "2022", "v": "2022"},
    {"n": "2021", "v": "2021"},
    {"n": "2020", "v": "2020"},
]}
_BY_FILTER = {"key": "by", "name": "排序", "value": [
    {"n": "最新", "v": "time"},
    {"n": "最热", "v": "hits"},
    {"n": "评分", "v": "score"},
]}

# 各分类的类型子分类（基于 vod_class 字段统计）
_CLASS_FILTERS = {
    "21": [{"n": "全部", "v": ""}, {"n": "动作", "v": "动作"}, {"n": "剧情", "v": "剧情"},
           {"n": "武侠", "v": "武侠"}, {"n": "古装", "v": "古装"}, {"n": "犯罪", "v": "犯罪"},
           {"n": "复仇", "v": "复仇"}],
    "22": [{"n": "全部", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "剧情", "v": "剧情"},
           {"n": "惊悚", "v": "惊悚"}, {"n": "犯罪", "v": "犯罪"}, {"n": "运动", "v": "运动"}],
    "24": [{"n": "全部", "v": ""}, {"n": "科幻", "v": "科幻"}, {"n": "动作", "v": "动作"},
           {"n": "冒险", "v": "冒险"}, {"n": "剧情", "v": "剧情"}, {"n": "悬疑", "v": "悬疑"},
           {"n": "爱情", "v": "爱情"}, {"n": "战争", "v": "战争"}, {"n": "恐怖", "v": "恐怖"},
           {"n": "灾难", "v": "灾难"}],
    "38": [{"n": "全部", "v": ""}, {"n": "古装", "v": "古装"}, {"n": "剧情", "v": "剧情"},
           {"n": "都市", "v": "都市"}, {"n": "言情", "v": "言情"}, {"n": "悬疑", "v": "悬疑"},
           {"n": "战争", "v": "战争"}, {"n": "犯罪", "v": "犯罪"}, {"n": "民国", "v": "民国"},
           {"n": "穿越", "v": "穿越"}, {"n": "奇幻", "v": "奇幻"}, {"n": "家庭", "v": "家庭"},
           {"n": "网剧", "v": "网剧"}, {"n": "罪案", "v": "罪案"}, {"n": "爱情", "v": "爱情"}],
    "39": [{"n": "全部", "v": ""}, {"n": "港剧", "v": "港剧"}, {"n": "港台", "v": "港台"},
           {"n": "台湾", "v": "台湾"}, {"n": "香港", "v": "香港"}, {"n": "都市", "v": "都市"},
           {"n": "喜剧", "v": "喜剧"}, {"n": "悬疑", "v": "悬疑"}, {"n": "情感", "v": "情感"},
           {"n": "罪案", "v": "罪案"}],
    "40": [{"n": "全部", "v": ""}, {"n": "欧美", "v": "欧美"}, {"n": "美剧", "v": "美剧"}],
    "41": [{"n": "全部", "v": ""}, {"n": "日剧", "v": "日剧"}, {"n": "日本", "v": "日本"},
           {"n": "韩国", "v": "韩国"}, {"n": "剧情", "v": "剧情"}],
    "44": [{"n": "全部", "v": ""}, {"n": "热血", "v": "热血"}, {"n": "搞笑", "v": "搞笑"},
           {"n": "恋爱", "v": "恋爱"}, {"n": "奇幻", "v": "奇幻"}, {"n": "冒险", "v": "冒险"},
           {"n": "古装", "v": "古装"}, {"n": "都市", "v": "都市"}, {"n": "玄幻", "v": "玄幻"},
           {"n": "治愈", "v": "治愈"}, {"n": "日常", "v": "日常"}, {"n": "励志", "v": "励志"},
           {"n": "美食", "v": "美食"}, {"n": "系统", "v": "系统"}, {"n": "脑洞", "v": "脑洞"},
           {"n": "逆袭", "v": "逆袭"}, {"n": "反转", "v": "反转"}, {"n": "异能", "v": "异能"}],
    "46": [{"n": "全部", "v": ""}, {"n": "真人秀", "v": "真人秀"}, {"n": "脱口秀", "v": "脱口秀"},
           {"n": "竞技", "v": "竞技"}, {"n": "音乐", "v": "音乐"}, {"n": "美食", "v": "美食"},
           {"n": "喜剧", "v": "喜剧"}, {"n": "推理", "v": "推理"}, {"n": "生活", "v": "生活"},
           {"n": "明星", "v": "明星"}, {"n": "文化", "v": "文化"}, {"n": "旅游", "v": "旅游"},
           {"n": "游戏", "v": "游戏"}, {"n": "益智", "v": "益智"}, {"n": "相声", "v": "相声"},
           {"n": "访谈", "v": "访谈"}, {"n": "竞演", "v": "竞演"}],
}

# 构建各分类的完整筛选器
FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    FILTERS[tid] = [
        {"key": "class", "name": "类型", "value": _CLASS_FILTERS.get(tid, [{"n": "全部", "v": ""}])},
        _YEAR_FILTER,
        _BY_FILTER,
    ]


# ============================================================
# Spider 主类
# ============================================================


class Spider(Spider):

    def getName(self):
        return "影巢影视"

    # ===== 初始化 =====
    def init(self, extend=""):
        if isinstance(extend, list):
            self.extend = ""
        else:
            self.extend = extend or ""

        self.header = {
            "User-Agent": UA,
            "Referer": HOST + "/",
            "Accept": "application/json, text/plain, */*",
        }

        # 首页缓存（5 分钟）
        self._home_cache = []
        self._home_cache_time = 0

    # ===== 网络工具 =====
    def _rsp_text(self, rsp):
        try:
            return rsp.text
        except Exception:
            try:
                return rsp.content.decode('utf-8', 'ignore')
            except Exception:
                return ""

    def _get_json(self, url, timeout=12):
        """GET 请求返回 JSON dict，异常返回 None"""
        try:
            rsp = self.fetch(url, headers=self.header, timeout=timeout)
            text = self._rsp_text(rsp)
            if not text:
                return None
            return json.loads(text)
        except Exception:
            return None

    def _txt(self, url, referer=None, timeout=12):
        """GET 文本，异常返回空"""
        headers = dict(self.header)
        if referer:
            headers["Referer"] = referer
        try:
            rsp = self.fetch(url, headers=headers, timeout=timeout)
            return self._rsp_text(rsp)
        except Exception:
            return ""

    def _match(self, pattern, text, flags=0):
        m = re.search(pattern, text, flags)
        return m.group(1) if m else ""

    # ===== 媒体判断 =====
    def _is_direct_media(self, url):
        url = (url or "").lower()
        return ".m3u8" in url or ".mp4" in url or ".flv" in url or ".mkv" in url

    def _is_official_source(self, url):
        url = (url or "").lower()
        keys = (
            "mgtv.com", "youku.com", "iqiyi.com", "qiyi.com",
            "v.qq.com", "qq.com", "bilibili.com", "le.com",
            "sohu.com", "pptv.com", "1905.com",
        )
        return any(k in url for k in keys) and not self._is_direct_media(url)

    def _is_dytt_share(self, url):
        """判断是否是电影天堂系的 share URL

        ★ 不能只认 "dytt" 子串: 分享页域名会轮换(vip.dytt-see.com / play.phimgood.com /
        play.xxx.com 等), 老逻辑遇到非 dytt 域名的 share 链接会漏判, 落到"其他 URL"
        分支原样返回 parse=0, 壳拿 HTML 页当视频播 -> 播放地址加载失败。
        统一按 /share/<16~64 位 hex> 形态识别。
        """
        url = (url or "").lower()
        if not url or self._is_direct_media(url):
            return False
        if "/share/" not in url:
            return False
        return bool(re.search(r'/share/[0-9a-f]{16,64}/?(?:[?#].*)?$', url)) or "dytt" in url

    def _is_real_m3u8(self, url, referer=None, timeout=8):
        """确认 url 返回的确实是 m3u8 播放列表(而不是 HTML 错误页)"""
        try:
            headers = {"User-Agent": UA, "Referer": referer or self._extract_referer(url)}
            rsp = self.fetch(url, headers=headers, timeout=timeout, allow_redirects=True)
            head = ""
            try:
                head = rsp.text[:400]
            except Exception:
                head = (rsp.content or b"")[:400].decode("utf-8", "ignore")
            return "#EXTM3U" in head
        except Exception:
            return False

    def _extract_referer(self, url):
        """从 URL 提取 origin 作为 Referer"""
        try:
            if "://" in url:
                scheme = url.split("://")[0]
                host = url.split("://")[1].split("/")[0]
                return scheme + "://" + host + "/"
        except Exception:
            pass
        return HOST + "/"

    # ===== 电影天堂 share URL 解析 =====
    # 分享页所属域名 ↔ 真实媒体域名不一定相同, 且这些域会轮换, 逐个试第一个能出 m3u8 的
    _DYTT_MEDIA_HOSTS = (
        "",                        # 空 = 用 share 页自身域名
        "https://vip.dytt-see.com",
        "https://play.phimgood.com",
        "https://play.dytt-see.com",
        "https://vip.phimgood.com",
    )

    def _resolve_dytt_share(self, share_url):
        """解析电影天堂 share URL，返回可用的 m3u8 直链（带重试与媒体域回退）"""
        if not share_url:
            return ""
        cache = getattr(self, '_dytt_cache', None)
        if cache is None:
            cache = self._dytt_cache = {}
        hit = cache.get(share_url)
        if hit and time.time() - hit[0] < 1800:
            return hit[1]

        for attempt in range(2):
            try:
                html = self._txt(share_url, referer=HOST + "/", timeout=10)
                if not html:
                    time.sleep(0.5)
                    continue
                # 页面 JS 中: const url = "/path/index.m3u8?sign=xxx";
                m3u8_path = self._match(r'const\s+url\s*=\s*"([^"]+)"', html)
                if not m3u8_path or ".m3u8" not in m3u8_path:
                    m3u8_path = self._match(r'url\s*=\s*"([^"]*\.m3u8[^"]*)"', html)
                if not m3u8_path:
                    return ""
                if m3u8_path.startswith("http"):
                    if self._is_real_m3u8(m3u8_path, self._extract_referer(share_url)):
                        cache[share_url] = (time.time(), m3u8_path)
                        return m3u8_path
                    return ""
                origin = self._extract_referer(share_url).rstrip("/")
                seen = set()
                for base in (origin,) + self._DYTT_MEDIA_HOSTS:
                    base = origin if base == "" else base
                    if not base or base in seen:
                        continue
                    seen.add(base)
                    cand = base + m3u8_path
                    if self._is_real_m3u8(cand, share_url):
                        cache[share_url] = (time.time(), cand)
                        return cand
                return ""
            except Exception:
                if attempt == 0:
                    time.sleep(0.5)
        return ""

    # ===== BFQ 官源解析 =====
    def _aes_cbc_decrypt_text(self, cipher_text):
        try:
            from Crypto.Cipher import AES
            key = cipher_text[-32:-16].encode("utf-8")
            iv = cipher_text[-16:].encode("utf-8")
            data = base64.b64decode(cipher_text[:-32])
            raw = AES.new(key, AES.MODE_CBC, iv).decrypt(data)
            pad = raw[-1] if raw else 0
            if 0 < pad <= 16:
                raw = raw[:-pad]
            return raw.decode("utf-8", "ignore")
        except Exception:
            return ""

    def _resolve_official_to_media(self, src_url):
        """用 bfq.txnp.cn 解析官源地址为 m3u8 直链"""
        if not src_url or not self._is_official_source(src_url):
            return ""
        try:
            page_url = "https://bfq.txnp.cn/player?url=" + quote(src_url, safe="")
            referer = "https://bfq.txnp.cn/excessive?url=" + quote(src_url, safe="")
            html = self._txt(page_url, referer=referer, timeout=12)
            result = self._match(r'let\s+result\s*=\s*"([^"]+)"', html, re.S)
            if not result:
                return ""
            text = self._aes_cbc_decrypt_text(result)
            if not text:
                return ""
            data = json.loads(text)
            video = ((data.get("video_info") or {}).get("video") or {})
            media = (video.get("url") or "").replace("\\/", "/")
            if media and self._is_direct_media(media):
                return media
        except Exception:
            pass
        return ""

    # ===== 内容字段处理 =====
    def _strip_tags(self, s):
        return re.sub(r'<[^>]+>', '', s or '').strip()

    # ===== 卡片格式 =====
    def _card(self, v):
        """API 视频卡片 -> TVBox 格式"""
        vid = v.get("vod_id", "")
        pic = v.get("vod_pic", "") or ""
        if pic.startswith("//"):
            pic = "https:" + pic
        return {
            "vod_id": str(vid),
            "vod_name": v.get("vod_name", ""),
            "vod_pic": _pg_img_wrap(pic),
            "vod_remarks": v.get("vod_remarks", "") or v.get("vod_year", "") or "HD",
        }

    # ===== 解析 play_url =====
    def _parse_play(self, play_from_raw, play_url_raw):
        """
        解析苹果CMS的 play_from 和 play_url
        play_from: "mgtv$$$dytt$$$mjzy"
        play_url: "1$url1#2$url2$$$第01集$url3#第02集$url4$$$..."
        返回 (play_from_list, play_url_list)
        """
        if not play_from_raw or not play_url_raw:
            return [], []

        from_list = play_from_raw.split("$$$")
        url_groups = play_url_raw.split("$$$")

        play_from = []
        play_url = []

        for i, from_name in enumerate(from_list):
            if i >= len(url_groups):
                break
            url_group = url_groups[i]
            if not url_group.strip():
                continue

            # 解析每集
            eps = url_group.split("#")
            ep_list = []
            for ep in eps:
                ep = ep.strip()
                if not ep:
                    continue
                if "$" in ep:
                    ep_name, ep_url = ep.split("$", 1)
                    ep_list.append("%s$%s" % (ep_name, ep_url))
                else:
                    # 纯URL无名称
                    ep_list.append("第%s集$%s" % (len(ep_list) + 1, ep))

            if ep_list:
                # ★ 线路名用真实域名：取本线路首集的 URL 主机（旧表只作兜底）
                _first_url = ep_list[0].split("$", 1)[1] if "$" in ep_list[0] else ""
                display_name = (host_label(_first_url)
                                or LINE_NAMES.get(from_name.strip(), '')
                                or from_name.strip())
                # 同名线路（不同 key 解析到同一域名）加序号，避免 $$$ 里出现重复名字
                if display_name in play_from:
                    _n = 2
                    while "%s-%d" % (display_name, _n) in play_from:
                        _n += 1
                    display_name = "%s-%d" % (display_name, _n)
                play_from.append(display_name)
                play_url.append("#".join(ep_list))

        return play_from, play_url

    # ============================================================
    # 首页
    # ============================================================

    def homeContent(self, filter):
        return {
            "class": CLASSES,
            "filters": FILTERS,
        }

    def homeVideoContent(self):
        """首页推荐：从API获取最新视频，带5分钟缓存"""
        now = int(time.time())
        if self._home_cache and now - self._home_cache_time < 300:
            return {"list": self._home_cache[:72]}

        # 获取最新视频列表
        url = API + "?ac=videolist&pg=1"
        data = self._get_json(url, timeout=10)
        videos = []
        if data and data.get("code") == 1:
            for v in data.get("list", []):
                videos.append(self._card(v))

        self._home_cache = videos[:72]
        self._home_cache_time = now
        return {"list": self._home_cache}

    # ============================================================
    # 分类列表
    # ============================================================

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = int(pg or 1)
            if page < 1:
                page = 1

            # 解析 extend
            ext = {}
            if extend:
                if isinstance(extend, dict):
                    ext = extend
                elif isinstance(extend, str):
                    try:
                        ext = json.loads(extend)
                    except Exception:
                        ext = {}

            # 检测是否需要客户端筛选（API 不支持 class/year 筛选）
            need_class_filter = bool(ext.get("class"))
            need_year_filter = bool(ext.get("year"))

            # 构建API参数（虽然API可能忽略class/year，仍然传递）
            params = {
                "ac": "videolist",
                "t": str(tid),
                "pg": str(page),
            }
            if ext.get("by"):
                params["by"] = ext["by"]

            url = API + "?" + urlencode(params)
            data = self._get_json(url, timeout=12)

            if not data or data.get("code") != 1:
                return {"page": page, "pagecount": 1, "limit": 20, "total": 0, "list": []}

            raw_list = data.get("list", [])
            pagecount = int(data.get("pagecount", 1))
            total = int(data.get("total", len(raw_list)))

            # 客户端筛选：按 vod_class 和 vod_year 过滤
            if need_class_filter or need_year_filter:
                class_kw = ext.get("class", "")
                year_kw = ext.get("year", "")
                filtered = []
                for v in raw_list:
                    vc = v.get("vod_class", "") or ""
                    vy = str(v.get("vod_year", "") or "")
                    if class_kw and class_kw not in vc:
                        continue
                    if year_kw and year_kw != vy:
                        continue
                    filtered.append(v)
                raw_list = filtered

            vods = [self._card(v) for v in raw_list]

            return {
                "list": vods,
                "page": page,
                "pagecount": pagecount,
                "limit": 20,
                "total": total,
            }
        except Exception:
            return {"page": 1, "pagecount": 1, "limit": 20, "total": 0, "list": []}

    # ============================================================
    # 详情页
    # ============================================================

    def detailContent(self, ids):
        if isinstance(ids, str):
            ids = [ids]
        vod_id = str(ids[0])

        url = API + "?ac=detail&ids=" + vod_id

        # 3次重试（解决间歇性"未找到数据"）
        data = None
        for attempt in range(3):
            data = self._get_json(url, timeout=12)
            if data and data.get("code") == 1 and data.get("list"):
                break
            time.sleep(0.5)

        if not data or data.get("code") != 1:
            return {"list": []}

        lst = data.get("list", [])
        if not lst:
            return {"list": []}

        d = lst[0]
        play_from_raw = d.get("vod_play_from", "") or ""
        play_url_raw = d.get("vod_play_url", "") or ""

        play_from, play_url = self._parse_play(play_from_raw, play_url_raw)

        if not play_url:
            return {"list": []}

        # 线路排序：直链 m3u8 优先，电影天堂 share 次之，官源垫后
        direct_from = []
        direct_url = []
        dytt_from = []
        dytt_url = []
        official_from = []
        official_url = []

        for pf, pu in zip(play_from, play_url):
            first_ep = pu.split("#")[0] if pu else ""
            first_url = first_ep.split("$", 1)[1] if "$" in first_ep else ""

            if self._is_direct_media(first_url):
                direct_from.append(pf)
                direct_url.append(pu)
            elif self._is_dytt_share(first_url):
                dytt_from.append(pf)
                dytt_url.append(pu)
            else:
                official_from.append(pf)
                official_url.append(pu)

        # 排序：直链 > 电影天堂 > 官源
        play_from = direct_from + dytt_from + official_from
        play_url = direct_url + dytt_url + official_url

        # 详情内容
        content = self._strip_tags(d.get("vod_content", ""))[:500]

        vod = {
            "vod_id": vod_id,
            "vod_name": d.get("vod_name", ""),
            "vod_pic": _pg_img_wrap(d.get("vod_pic", "") or ""),
            "type_name": d.get("type_name", ""),
            "vod_year": d.get("vod_year", ""),
            "vod_area": d.get("vod_area", ""),
            "vod_remarks": d.get("vod_remarks", "") or "HD",
            "vod_actor": d.get("vod_actor", ""),
            "vod_director": d.get("vod_director", ""),
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from) if play_from else "影巢影视",
            "vod_play_url": "$$$".join(play_url) if play_url else "",
        }
        return {"list": [vod]}

    # ============================================================
    # 搜索
    # ============================================================

    def searchContent(self, key, quick, pg="1"):
        try:
            page = int(pg or 1)
            if page < 1:
                page = 1

            params = {
                "wd": key,
                "pg": str(page),
            }
            url = API + "?" + urlencode(params)
            data = self._get_json(url, timeout=12)

            if data and data.get("code") == 1:
                vods = [self._card(v) for v in data.get("list", [])]
                if vods:
                    return {"list": vods}

            return {"list": []}
        except Exception:
            return {"list": []}

    # ============================================================
    # 播放解析
    # ============================================================

    def playerContent(self, flag, id, vipFlags):
        if not id:
            return {"parse": 0, "playUrl": "", "url": ""}

        play_url = str(id).replace("\\/", "/")

        # 1. 直链媒体（m3u8/mp4）→ 直接播放
        if self._is_direct_media(play_url):
            is_m3u8 = ".m3u8" in play_url.lower()
            media_referer = self._extract_referer(play_url)
            return {
                "parse": 0,
                "playUrl": "",
                "url": play_url,
                "header": {
                    "User-Agent": UA,
                    "Referer": media_referer,
                },
                "format": "application/x-mpegURL" if is_m3u8 else "",
                "contentType": "application/x-mpegURL" if is_m3u8 else "",
            }

        # 2. 电影天堂 share URL → 解析为 m3u8 直链
        if self._is_dytt_share(play_url):
            resolved = self._resolve_dytt_share(play_url)
            if resolved and self._is_direct_media(resolved):
                is_m3u8 = ".m3u8" in resolved.lower()
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": resolved,
                    "header": {
                        "User-Agent": UA,
                        # 分享页域名做 Referer 才能通过防盗链, 用分享页 origin 而不是媒体域
                        "Referer": self._extract_referer(play_url),
                    },
                    "format": "application/x-mpegURL" if is_m3u8 else "",
                    "contentType": "application/x-mpegURL" if is_m3u8 else "",
                }
            # 解析失败 → 交给壳子嗅探
            return {
                "parse": 1,
                "playUrl": "",
                "url": play_url,
                "header": {
                    "User-Agent": UA,
                    "Referer": HOST + "/",
                },
            }

        # 3. 官源（iqiyi/youku/qq/mgtv 等）→ BFQ 解析出真实直链
        if self._is_official_source(play_url):
            resolved = self._resolve_official_to_media(play_url)
            if resolved and self._is_direct_media(resolved):
                is_m3u8 = ".m3u8" in resolved.lower()
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": resolved,
                    "header": {
                        "User-Agent": UA,
                        "Referer": "https://bfq.txnp.cn/",
                    },
                    "format": "application/x-mpegURL" if is_m3u8 else "",
                    "contentType": "application/x-mpegURL" if is_m3u8 else "",
                }
            # BFQ 解析失败 → 交给壳子用原始URL嗅探
            return {
                "parse": 1,
                "playUrl": "",
                "url": play_url,
                "header": {
                    "User-Agent": UA,
                    "Referer": HOST + "/",
                },
            }

        # 4. 其他URL：是网页就交给壳嗅探（parse=0 把 HTML 当视频播 = 播放地址加载失败）
        look_like_page = play_url.rstrip("/").endswith((".html", ".htm", ".php", ".asp", ".aspx", "/share")) \
            or re.search(r'/(share|player|play|vodplay|video)/[^/]*$', play_url) is not None
        return {
            "parse": 1 if look_like_page else 0,
            "playUrl": "",
            "url": play_url,
            "header": {
                "User-Agent": UA,
                "Referer": HOST + "/",
            },
        }

    # ===== 本地代理 =====
    def localProxy(self, param):
        return [200, "video/MP2T", b"", ""]

    # ===== 清理 =====
    def destroy(self):
        pass

    def close(self):
        self.destroy()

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
