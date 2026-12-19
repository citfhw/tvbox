# -*- coding: utf-8 -*-
"""
UU影视 — 内置 5 站聚合 Py 源（MacCMS provide 标准接口）

来源: C:/Users/Administrator/Downloads/UU影视.apk
      APK 内 assets/cmsapi.json 明文列出 5 个采集站，本脚本按该清单 1:1 还原。
      2026-12-19 逆向：APK 为 Sagittarius 加固，dex 字符串加密；核心站单在明文 assets，
      5 站均为标准 MacCMS provide/vod JSON 接口（与本地 [高清]光影/奶酪 同族）。

内置站点（cmsapi.json 原样，2026-12-19 全部实测可达）:
  DY  dyttzy.tv       https://api.dyttcj.com/api.php/provide/vod        线路 dytt$$$dyttm3u8
  MD  www.mdzyapi.com https://www.mdzyapi.com/api.php/provide/vod       线路 modum3u8
  TY  tyyszyapi.com   https://tyyszyapi.com/api.php/provide/vod         线路 tym3u8
  FB  bfzy.tv         https://apibfzy.com/api.php/provide/vod/          线路 bfzym3u8
  HH  hhzyapi.com     https://hhzyapi.com/api.php/provide/vod/          线路 hhm3u8

实测要点（2026-12-19）:
  - 5 站列表/详情 ac=videolist/ac=detail 均可用，每分类 20 条。
  - DY/HH 的「电影」「电视剧」等一级分类为空，内容在子类（type_pid>0）；
    主 tab 必须映射到非空默认子类，不能直接用 t=1/2。
  - TY 站 type_pid 全为 null，但按 type_id 请求正常；TY 站**不支持搜索**
    (wd 参数返回「暂不支持搜索」纯文本)，搜索时自动跳过。
  - DY/HH 详情含两条线路：xxx（share 页）与 xxxm3u8（直链）。
    直链线路 parse=0 优先；share 页线路交壳嗅探(parse=1)。
  - 图片 URL 接口已返回完整 http 链接，仅相对路径才补全。

聚合策略:
  - 首页 6 个主 tab（电影/电视剧/综艺/动漫/短剧/更多），每 tab 并发请求 5 站对应分类。
  - 卡片按片名去重，vod_id 用 base64 token 编码来源站索引，详情只查来源站（1 请求）。
  - 分类/搜索支持 extend.site 指定单站（0-4），不指定则全站并发。
  - 详情线路名 =「真实中文站名-原线路名」，如 电影天堂资源-dyttm3u8、暴风资源-bfzym3u8、
    豪华资源-hhm3u8；直接用中文站名分辨来源。
    中文站名：电影天堂资源/魔都资源/天涯影视资源/暴风资源/豪华资源（2026-12-19 官网实时核对）。
    直链线路在前、播放页线路(parse=1)在后。

特性:
  - 仅用 Python 标准库，不依赖 requests/lxml/js2py 或外部 jar（精简壳可跑）。
  - 继承 base.spider.Spider，拿壳注入的 net/local/getProxyUrl（含离线兜底）。
"""
# @header({"searchable":1,"filterable":1,"quickSearch":1,"title":"UU影视","lang":"py"})

import base64
import json
import re
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

try:
    _SSL_CTX = ssl._create_unverified_context()
except Exception:
    _SSL_CTX = None

try:
    import sys
    sys.path.append('..')
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = object

UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")

# ---------------- 站点清单（来自 APK assets/cmsapi.json）----------------
# idx 固定，用于 token 编码；no_search 的站搜索自动跳过。
# name: 站点缩写（备注前缀用）；cn: 官网真实中文站名（线路名、筛选选项用）。
# domain: 官方主域标签（备查；线路名已改用 cn 中文站名，不再展示域名）。
# 中文名/官方域名均由 2026-12-19 实时抓取各站首页 title/logo/公告 + 采集接口核对确认。
SITES = [
    {"name": "DY", "cn": "电影天堂资源", "domain": "dyttcj.com", "host": "dyttzy.tv", "api": "https://api.dyttcj.com/api.php/provide/vod",
     "play": "dytt$$$dyttm3u8", "search": True},
    {"name": "MD", "cn": "魔都资源", "domain": "mdzyapi.com", "host": "www.mdzyapi.com", "api": "https://www.mdzyapi.com/api.php/provide/vod",
     "play": "modum3u8", "search": True},
    {"name": "TY", "cn": "天涯影视资源", "domain": "tyyszyapi.com", "host": "tyyszyapi.com", "api": "https://tyyszyapi.com/api.php/provide/vod",
     "play": "tym3u8", "search": False},   # 站点返回「暂不支持搜索」
    {"name": "FB", "cn": "暴风资源", "domain": "bfzy.tv", "host": "bfzy.tv", "api": "https://apibfzy.com/api.php/provide/vod/",
     "play": "bfzym3u8", "search": True},
    {"name": "HH", "cn": "豪华资源", "domain": "hhzyapi.com", "host": "hhzyapi.com", "api": "https://hhzyapi.com/api.php/provide/vod/",
     "play": "hhm3u8", "search": True},
]

# 每站分类表（cmsapi.json.vod_class 的 type_id -> type_name），供筛选与子类映射使用。
TYPE_NAMES = {
    0: {1: "电影", 2: "电视剧", 3: "综艺", 4: "动漫", 6: "动作片", 7: "喜剧片", 8: "爱情片",
        9: "科幻片", 10: "恐怖片", 11: "剧情片", 12: "战争片", 13: "国产剧", 14: "香港剧",
        15: "韩国剧", 16: "欧美剧", 20: "记录片", 21: "台湾剧", 22: "日本剧", 23: "海外剧",
        24: "泰国剧", 25: "大陆综艺", 26: "港台综艺", 27: "日韩综艺", 28: "欧美综艺",
        29: "国产动漫", 30: "日韩动漫", 31: "欧美动漫", 32: "港台动漫", 33: "海外动漫",
        34: "伦理片", 36: "短剧", 37: "动画片"},
    1: {1: "国产动漫", 2: "日韩动漫", 3: "欧美动漫", 4: "港台动漫", 5: "动漫电影", 6: "里番动漫",
        7: "电影", 8: "电视剧", 9: "综艺", 10: "动作片", 11: "喜剧片", 12: "爱情片", 13: "科幻片",
        14: "恐怖片", 15: "剧情片", 16: "战争片", 17: "惊悚片", 18: "家庭片", 19: "古装片",
        20: "历史片", 21: "悬疑片", 22: "犯罪片", 23: "灾难片", 24: "记录片", 25: "短片",
        26: "国产剧", 27: "香港剧", 28: "韩国剧", 29: "欧美剧", 30: "台湾剧", 31: "日本剧",
        32: "海外剧", 33: "泰国剧", 34: "大陆综艺", 35: "港台综艺", 36: "日韩综艺", 37: "欧美综艺",
        38: "短剧", 39: "伦理片", 40: "体育", 41: "足球", 42: "AI漫剧"},
    2: {6: "动作片", 7: "喜剧片", 8: "爱情片", 9: "科幻片", 10: "恐怖片", 11: "剧情片", 12: "战争片",
        13: "国产剧", 14: "欧美剧", 15: "韩国剧", 16: "日本剧", 17: "港台剧", 18: "台湾剧",
        19: "泰国剧", 20: "纪录片", 23: "海外剧", 25: "大陆综艺", 26: "日韩综艺", 27: "港台综艺",
        28: "欧美综艺", 29: "国产动漫", 30: "日韩动漫", 31: "欧美动漫", 39: "动画片", 44: "港台动漫",
        45: "海外动漫", 54: "短剧", 55: "伦理", 64: "女频恋爱", 65: "反转爽剧", 66: "古装仙侠",
        67: "年代穿越", 68: "脑洞悬疑", 69: "现代都市", 73: "ai短剧"},
    3: {20: "电影", 21: "动作片", 22: "喜剧片", 23: "恐怖片", 24: "科幻片", 25: "爱情片",
        26: "剧情片", 27: "战争片", 28: "纪录片", 29: "理论片", 30: "电视剧", 31: "国产剧",
        32: "欧美剧", 33: "香港剧", 34: "韩国剧", 35: "台湾剧", 36: "日本剧", 37: "海外剧",
        38: "泰国剧", 39: "动漫", 40: "国产动漫", 41: "日韩动漫", 42: "欧美动漫", 43: "港台动漫",
        44: "海外动漫", 45: "综艺", 46: "大陆综艺", 47: "港台综艺", 48: "日韩综艺", 49: "欧美综艺",
        50: "动画片", 51: "电影解说", 52: "预告片", 53: "体育赛事", 54: "足球", 55: "篮球",
        56: "网球", 57: "斯诺克", 58: "短剧大全", 59: "重生民国", 60: "穿越年代", 61: "现代言情",
        62: "反转爽文", 63: "女恋总裁", 64: "闪婚离婚", 65: "都市脑洞", 66: "古装仙侠", 67: "福利",
        68: "AI漫剧"},
    4: {1: "电视剧", 2: "电影", 3: "欧美剧", 4: "香港剧", 5: "韩国剧", 6: "日本剧", 7: "马泰剧",
        8: "伦理片", 9: "动作片", 10: "爱情片", 11: "喜剧片", 12: "科幻片", 13: "恐怖片", 14: "剧情片",
        15: "战争片", 16: "记录片", 17: "动漫", 20: "国产剧", 23: "动画片", 24: "国产动漫",
        25: "日本动漫", 26: "欧美动漫", 27: "综艺", 28: "台湾剧", 30: "大陆综艺", 31: "日韩综艺",
        32: "港台综艺", 33: "欧美综艺", 34: "灾难片", 35: "悬疑片", 36: "犯罪片", 37: "奇幻片",
        38: "短剧", 39: "预告片", 40: "体育赛事", 41: "足球", 42: "篮球", 43: "台球", 44: "其他赛事",
        45: "古装仙侠", 46: "现代都市", 47: "穿越年代", 48: "言情总裁", 49: "重生民国", 50: "反转爽剧",
        51: "脑洞悬疑", 52: "擦边短剧", 53: "AI漫剧"},
}

# 主 tab -> 每站在此 tab 下「默认非空子类」的 type_id（parent 空时用它兜底）
# key: tab tid；value: {site_idx: 默认 type_id}。未列出的站用站点自身该类的入口。
DEFAULT_TID = {
    "1": {0: 6, 1: 10, 2: 6, 3: 21, 4: 9},      # 电影
    "2": {0: 13, 1: 26, 2: 13, 3: 31, 4: 3},     # 电视剧
    "3": {0: 25, 1: 34, 2: 25, 3: 46, 4: 30},    # 综艺
    "4": {0: 29, 1: 1, 2: 29, 3: 40, 4: 24},     # 动漫
    "5": {0: 36, 1: 38, 2: 54, 3: 58, 4: 38},    # 短剧
    "9": {0: 36, 1: 38, 2: 54, 3: 58, 4: 38},    # 更多默认落短剧
}
TABS = [("1", "电影"), ("2", "电视剧"), ("3", "综艺"), ("4", "动漫"), ("5", "短剧"), ("9", "更多")]
YEARS = ['全部'] + [str(y) for y in range(2026, 1999, -1)]
AREAS = ['全部', '中国大陆', '大陆', '中国香港', '香港', '中国台湾', '台湾', '美国', '日本',
         '韩国', '泰国', '英国', '法国', '印度', 'other']
BY_LIST = [('默认', ''), ('按时间', 'time'), ('按评分', 'score'), ('按热度', 'hits')]
TIMEOUT = 12
MAX_WORKERS = 6


# ---------------- token：把来源站编码进 vod_id ----------------
def _token(site_idx, vid, name=""):
    raw = json.dumps({"s": int(site_idx), "v": str(vid), "n": str(name)},
                     ensure_ascii=False, separators=(',', ':'))
    return "u" + base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")


def _untoken(tok):
    s = str(tok or "")
    if s.startswith("u"):
        s = s[1:]
    s += "=" * (-len(s) % 4)
    return json.loads(base64.urlsafe_b64decode(s.encode("ascii")).decode("utf-8"))


def _num(v):
    try:
        return float(v)
    except Exception:
        return 0.0


def _need_parse(url):
    """非直链（share 页 / play 页，无视频扩展名）交壳嗅探；直链 m3u8/mp4 直连。
    DY 的 /share/<hash> 与 HH 的 /play/<id> 都是播放页，必须 parse=1。"""
    u = str(url or "").split("?", 1)[0].split("#", 1)[0].lower().strip()
    return not bool(re.search(r"\.(m3u8|mp4|flv|ts)$", u))


def _parse_json(text):
    text = (text or "").strip().lstrip('\ufeff')
    try:
        return json.loads(text)
    except Exception:
        return None


def _http_get(url, timeout=TIMEOUT, referer=""):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    if referer:
        h["Referer"] = referer
    req = Request(url, headers=h)
    if _SSL_CTX is not None:
        r = urlopen(req, timeout=timeout, context=_SSL_CTX)
    else:
        r = urlopen(req, timeout=timeout)
    try:
        return r.read().decode("utf-8", "ignore")
    finally:
        try:
            r.close()
        except Exception:
            pass


def _api_query(site_idx, params, timeout=TIMEOUT):
    """请求单站 provide 接口；返回 (site_idx, data_dict) 或 (site_idx, None)。"""
    s = SITES[site_idx]
    url = s["api"].rstrip("/") + "?" + urlencode(params)
    try:
        d = _parse_json(_http_get(url, timeout=timeout, referer="https://" + s["host"] + "/"))
    except Exception:
        return site_idx, None
    if not isinstance(d, dict) or d.get("code") != 1:
        return site_idx, None
    return site_idx, d


def _card(site_idx, v):
    pic = str(v.get("vod_pic") or "")
    if pic.startswith("/"):
        pic = "https://" + SITES[site_idx]["host"] + pic
    name = str(v.get("vod_name") or "")
    return {
        "vod_id": _token(site_idx, v.get("vod_id"), name),
        "vod_name": name,
        "vod_pic": pic,
        "vod_remarks": str(v.get("vod_remarks") or "") or (str(v.get("vod_year") or "") + " " + SITES[site_idx]["name"]).strip(),
    }


def _site_arg(extend):
    """extend.site -> 站索引 int 或 None（全站）。"""
    ext = extend if isinstance(extend, dict) else {}
    val = ext.get("site", "")
    val = str(val).strip()
    if val.isdigit() and 0 <= int(val) < len(SITES):
        return int(val)
    return None


def _sort_items(raw, by):
    if by == "time":
        return sorted(raw, key=lambda v: str(v.get("vod_time") or ""), reverse=True)
    if by == "score":
        return sorted(raw, key=lambda v: _num(v.get("vod_score")), reverse=True)
    if by == "hits":
        return sorted(raw, key=lambda v: _num(v.get("vod_hits") or v.get("vod_play_num")), reverse=True)
    return raw


class Spider(BaseSpider):
    def __init__(self):
        self.init()

    def getName(self):
        return "UU影视"

    def getDependence(self):
        return ""

    def init(self, extend=""):
        self._detail_cache = {}
        self._home_cache = None
        self._home_ts = 0

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        classes = [{"type_id": tid, "type_name": name} for tid, name in TABS]
        filters = {}
        if filter:
            site_vals = [{"n": "全部站点", "v": ""}] + [
                {"n": s["cn"], "v": str(i)} for i, s in enumerate(SITES)]
            for tid, _ in TABS:
                filters[tid] = [
                    {"key": "site", "name": "站点", "value": site_vals},
                    {"key": "year", "name": "年份",
                     "value": [{"n": y, "v": "" if y == "全部" else y} for y in YEARS]},
                    {"key": "area", "name": "地区",
                     "value": [{"n": a, "v": "" if a == "全部" else a} for a in AREAS]},
                    {"key": "by", "name": "排序",
                     "value": [{"n": n, "v": v} for n, v in BY_LIST]},
                ]
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        now = int(time.time())
        if self._home_cache is not None and now - self._home_ts < 300:
            return {"list": self._home_cache[:60]}
        results = self._fetch_tabs("9", 1, None)
        vods = []
        for si, d in results:
            for v in (d.get("list") or []):
                vods.append(_card(si, v))
        seen, out = set(), []
        for c in vods:
            k = c["vod_name"]
            if k and k not in seen:
                seen.add(k)
                out.append(c)
        self._home_cache, self._home_ts = out, now
        return {"list": out[:60]}

    # ---------- 并发取某 tab 各站数据 ----------
    def _fetch_tabs(self, tid, pg, only_site=None):
        idxs = [only_site] if only_site is not None else list(range(len(SITES)))
        defaults = DEFAULT_TID.get(str(tid), DEFAULT_TID["9"])
        params_by_site = {}
        for i in idxs:
            t = defaults.get(i)
            if t is None:
                continue
            params_by_site[i] = {"ac": "videolist", "t": str(t), "pg": str(pg)}
        out = []
        if not params_by_site:
            return out
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            jobs = {ex.submit(_api_query, i, p): i for i, p in params_by_site.items()}
            for job in as_completed(jobs):
                i = jobs[job]
                try:
                    _, d = job.result()
                except Exception:
                    d = None
                if d:
                    out.append((i, d))
        return out

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        ext = extend if isinstance(extend, dict) else {}
        try:
            page = int(pg) if str(pg).isdigit() else 1
        except Exception:
            page = 1
        only = _site_arg(ext)
        results = self._fetch_tabs(str(tid), page, only)

        raw = []
        for si, d in results:
            for v in (d.get("list") or []):
                if isinstance(v, dict):
                    raw.append((si, v))
        raw = _sort_items(raw, str(ext.get("by") or ""))

        year = str(ext.get("year") or "").strip()
        area = str(ext.get("area") or "").strip()
        if year or area:
            tmp = []
            for si, v in raw:
                if year and year not in str(v.get("vod_year") or ""):
                    continue
                if area and area.lower() not in str(v.get("vod_area") or "").lower():
                    continue
                tmp.append((si, v))
            raw = tmp

        seen, cards = set(), []
        for si, v in raw:
            name = str(v.get("vod_name") or "")
            if name and name in seen:
                continue
            if name:
                seen.add(name)
            cards.append(_card(si, v))

        pagecount = 1
        for _, d in results:
            try:
                pagecount = max(pagecount, int(d.get("pagecount") or 1))
            except Exception:
                pass
        return {"page": page, "pagecount": pagecount, "limit": 20, "list": cards}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        raw = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        try:
            info = _untoken(raw)
        except Exception:
            return {"list": []}
        si, vid = int(info.get("s", 0)), str(info.get("v") or "")
        if not (0 <= si < len(SITES)) or not vid:
            return {"list": []}

        d = self._detail_cache.get(vid + "@" + str(si))
        if d is None:
            for _ in range(2):
                _, d = _api_query(si, {"ac": "detail", "ids": quote(vid)})
                if d and d.get("list"):
                    self._detail_cache[vid + "@" + str(si)] = d
                    break
                time.sleep(0.25)
        if not d or not d.get("list"):
            return {"list": []}
        v = d["list"][0]

        site = SITES[si]
        flags = [x.strip() for x in str(v.get("vod_play_from") or "").split("$$$") if x.strip()] or ["线路"]
        blocks = [x for x in str(v.get("vod_play_url") or "").split("$$$") if x]
        play_list = []
        for i, blk in enumerate(blocks):
            eps = []
            for seg in blk.split("#"):
                seg = seg.strip()
                if not seg:
                    continue
                if "$" in seg:
                    nm, url = seg.split("$", 1)
                else:
                    nm, url = "第%d集" % (len(eps) + 1), seg
                if not url.startswith("http"):
                    continue
                eps.append("%s$%s" % (nm.replace("$", "＄").replace("#", "＃"), url))
            if not eps:
                continue
            flag = flags[i] if i < len(flags) else ("线路%d" % (i + 1))
            # 按首集 URL 判定直链/播放页；DY /share/、HH /play/ 均交壳嗅探(parse=1)
            first_url = eps[0].split("$", 1)[-1]
            # 线路名 = 真实中文站名-原线路名，如 电影天堂资源-dyttm3u8。
            play_list.append({"parse": 1 if _need_parse(first_url) else 0,
                              "playBits": "%s-%s" % (site["cn"], flag),
                              "urls": "#".join(eps)})
        if not play_list:
            return {"list": []}
        # 直链线路优先，播放页线路垫后（对齐指南线路排序规范）
        play_list.sort(key=lambda p: p.get("parse", 0))

        pic = str(v.get("vod_pic") or "")
        if pic.startswith("/"):
            pic = "https://" + SITES[si]["host"] + pic
        return {"list": [{
            "vod_id": raw,
            "vod_name": str(v.get("vod_name") or info.get("n") or ""),
            "vod_pic": pic,
            "vod_year": str(v.get("vod_year") or ""),
            "vod_area": str(v.get("vod_area") or ""),
            "vod_remarks": str(v.get("vod_remarks") or ""),
            "vod_actor": str(v.get("vod_actor") or ""),
            "vod_director": str(v.get("vod_director") or ""),
            "vod_content": re.sub(r"<[^>]+>", "", str(v.get("vod_content") or "")),
            "vod_play_from": "$$$".join(p["playBits"] for p in play_list),
            "vod_play_url": "$$$".join(p["urls"] for p in play_list),
            "vod_play_list": play_list,
        }]}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        key = str(key or "").strip()
        if not key:
            return {"list": []}
        try:
            page = int(pg) if str(pg).isdigit() else 1
        except Exception:
            page = 1
        idxs = [i for i, s in enumerate(SITES) if s["search"]]
        out = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            jobs = {ex.submit(_api_query, i, {"ac": "search", "wd": key, "pg": str(page)}): i
                    for i in idxs}
            for job in as_completed(jobs):
                i = jobs[job]
                try:
                    _, d = job.result()
                except Exception:
                    d = None
                for v in ((d or {}).get("list") or []):
                    if isinstance(v, dict) and v.get("vod_id"):
                        c = _card(i, v)
                        c["vod_remarks"] = "%s · %s" % (SITES[i]["name"], c["vod_remarks"])
                        out.append(c)
        seen, cards = set(), []
        for c in out:
            k = (c["vod_name"], c["vod_remarks"].split(" · ")[0])
            if c["vod_name"] and k in seen:
                continue
            if c["vod_name"]:
                seen.add(k)
            cards.append(c)
        return {"list": cards}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "").strip()
        if not url.startswith("http"):
            return {"parse": 0, "url": "", "msg": "播放地址无效", "code": 1}
        sp = urlsplit(url)
        ref = "%s://%s/" % (sp.scheme, sp.netloc)
        # 非视频扩展名（share/play 页）交壳嗅探；直链 m3u8/mp4 直连
        parse = 1 if _need_parse(url) else 0
        return {"parse": parse, "url": url,
                "header": {"User-Agent": UA, "Referer": ref, "Origin": ref.rstrip("/")},
                "code": 0}

    def localProxy(self, param):
        return [404, "text/plain", "Not Found"]

    def liveContent(self, url=""):
        return {"list": []}

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|ts)(?:[?#]|$)", str(url), re.I))

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass


# ---------------- 模块级入口（Chaquopy 以模块函数导出）----------------
_SP = None


def _spider():
    global _SP
    if _SP is None:
        _SP = Spider()
    return _SP


def init(s):
    _SP = s
    try:
        s.init()
    except Exception:
        pass


def getName(s):
    return "UU影视"


def getDependence(s):
    return ""


def homeContent(s, filter=False):
    return s.homeContent(filter)


def homeVideoContent(s):
    return s.homeVideoContent()


def categoryContent(s, tid, pg, filter=False, extend=None):
    return s.categoryContent(tid, pg, filter, extend)


def detailContent(s, ids):
    return s.detailContent(ids)


def searchContent(s, key, quick=False, pg="1"):
    return s.searchContent(key, quick, pg)


def playerContent(s, flag, id, vipFlags=None):
    return s.playerContent(flag, id, vipFlags)


def localProxy(s, param):
    return s.localProxy(param)
