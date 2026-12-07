# -*- coding: utf-8 -*-

import sys
import os
import re
import json
import time
import gzip
import ssl
import html as html_lib
import threading
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed, wait, FIRST_COMPLETED

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except ImportError:
    BaseSpider = object

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 "
      "Mobile/15E148 Safari/604.1")

# ★ TMDB 官网(数据来源): 分类 / tab / 筛选口径全部对齐这个站点的页面结构
#   https://www.themoviedb.org  —— 影片详情页的「类型 / 发行日期 / 评分 / 语言 / 地区」
#   就是本脚本 _filters_for() 那 6 组筛选的原型; 剧集与电影在官网也是两套 genre id。
TMDB_SITE = "https://www.themoviedb.org"
TMDB_API = "https://api.tmdb.org/3"
# ★ 2026-12-01 实测: api.themoviedb.org 在部分网络(含本机)直接不可达, 20s 超时才失败, 整个源全挂;
#   api.tmdb.org 是官方同一套接口的另一域名, 1s 内正常返回 → 主用它, 原域名留作兜底
TMDB_HOSTS = ["https://api.tmdb.org/3", "https://api.themoviedb.org/3"]
TMDB_IMG = "https://image.tmdb.org/t/p"
DEFAULT_KEY = "7507cde1025c02b8cf583894e7b30cc4"
TIMEOUT = 12
FAST_TIMEOUT = 7
PAGE_SIZE = 20
# 真 m3u8 清单的分片数下限(实测真线 285~1850 片, 假线 1~4 片), 少于它的按假线处理
MIN_SEGS = 8
# ★ 线路裁剪(2026-12-01 13:00 用户要求): 最多留 3 条, 最少 2 条
#   规则: 干净线够 3 条 → 含广告/可能含广告全部删; 不足 → 用「可能含广告」补齐;
#         「含广告」只在凑不到 2 条时才垫底补位。多留无益: 片头广告换线躲不掉, 只会让用户多翻页。
KEEP_LINES = 3
MIN_KEEP = 2
# ★2026-12-02 搜索预算: 「采集站全未命中」的片(正是点开后要走自动换源那批)原来要
#   批1 等满 4.0s + 原名补搜 12 站再等 3.0s = 7s 才肯返回空, 用户干等 7 秒才看到换源。
#   现在给整段搜索一个总预算(SEARCH_BUDGET), 批1 收工线 3.2s, 补搜最多 2.0s 且只打 8 站。
#   实测空结果 7.0s -> 5.0s; 有线路的片不受影响(批1 命中够 3 条即 cull 收工)。
SEARCH_BUDGET = 5.6

# ★ 筛选(2026-12-01 14:00 对齐 themoviedb.org 的筛选口径): 类型 / 发行日期 / 评分 / 语言 / 排序
#   tab 本身已经定了「最新·热门·高分 × 电影·剧集」, 所以排序只作兜底项放最后
SORT_OPTS = [("默认", ""), ("热门", "pop"), ("最新", "new"), ("高分", "top")]
DATE_OPTS = [("全部", ""), ("今年", "ytd"), ("去年", "last"), ("近三年", "y3"),
             ("2020年代", "2020s"), ("2010年代", "2010s"), ("2000年代", "2000s"), ("2000年前", "old")]
RATE_OPTS = [("全部", ""), ("6分以上", "6"), ("7分以上", "7"), ("8分以上", "8"), ("9分以上", "9")]
LANG_OPTS = [("全部", ""), ("中文", "zh"), ("英语", "en"), ("日语", "ja"), ("韩语", "ko")]
# ★ 地区: 原「国产剧/日韩剧/欧美剧」三个 tab 下线后的入口(TMDB `with_origin_country`, 多值用 | 表示或)
REGION_OPTS = [("全部", ""), ("国产", "CN"), ("港台", "TW|HK"), ("日韩", "JP|KR"),
               ("欧美", "US|GB|FR|DE"), ("其他", "TH|IN|ES|TR")]
# 类型 = TMDB genre id; 电影与剧集的 id **不通用**(剧集没有 10752 战争, 有 10759/10765/10764)
GENRES = {
    "mv": [("动作", 28), ("喜剧", 35), ("科幻", 878), ("悬疑", 9648), ("恐怖", 27),
           ("爱情", 10749), ("动画", 16), ("犯罪", 80), ("剧情", 18), ("战争", 10752)],
    "tv": [("剧情", 18), ("喜剧", 35), ("悬疑", 9648), ("犯罪", 80), ("动画", 16),
           ("动作冒险", 10759), ("科幻奇幻", 10765), ("真人秀", 10764), ("纪录", 99)],
}


def _filters_for(kind):
    """一个分类的筛选面板: 类型 / 地区 / 发行日期 / 评分 / 语言 / 排序

    2026-12-01 14:52: tab 只留「最新/热门/高分 × 电影·剧集」, 原来那些
    「动作片/科幻片/恐怖片…」「国产剧/日韩剧/欧美剧」全靠这两组筛选取回。
    """
    return [
        {"key": "genre", "name": "类型",
         "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": str(g)} for n, g in GENRES[kind]]},
        {"key": "region", "name": "地区", "value": [{"n": n, "v": v} for n, v in REGION_OPTS]},
        {"key": "date", "name": "发行日期", "value": [{"n": n, "v": v} for n, v in DATE_OPTS]},
        {"key": "rate", "name": "评分", "value": [{"n": n, "v": v} for n, v in RATE_OPTS]},
        {"key": "lang", "name": "语言", "value": [{"n": n, "v": v} for n, v in LANG_OPTS]},
        {"key": "sort", "name": "排序", "value": [{"n": n, "v": v} for n, v in SORT_OPTS]},
    ]


FILTERS = {"mv": _filters_for("mv"), "tv": _filters_for("tv")}

# ★ 顺序 = 「真线优先 + 搜索耗时升序」(2026-12-01 实测): 线程池只有 6 个坑, 且拿满 4 条
#   就早退, 所以能出真 m3u8(清单数百~数千片)的站必须排在只会吐 1~4 片占位清单的站前面。
# ★ 站点质量台账(2026-12-01 用《庆余年》《钢铁侠》《狂飙》《霸王别姬》4 部片逐站实测)
#   字段: ad 广告档(0=4 次采样均未见 1=偶发/可能含广告 2=必含广告)
#         hd 历史最高画质(ffprobe 实测最��值) / spd 清单首包基准秒(越小越快)
#   顺序即「ad 升序 → hd 降序 → spd 升序」, 新站接入按同一口径插队, 不要凭感觉挪
SITE_Q = {
    "母鸡资源": (0, 1080, 0.80),
    # ★ 魔都 2026-12-01 15:35 由 ad=0 升 1: 实机播《卡西莫多：巴黎灵魂》起播首帧出现
    #   「本片由『开元棋牌 398476.com』赞助播出 主营:体育PK10 电子娱乐,电子游艺」，
    #   4 秒后即为正片。此前 4 片 × 1.5s 抽帧全部漏检 —— 说明该站广告极短（<1.5s），
    #   1.5s 抽帧不可靠，必须看**起播首帧**。1 次/5 片 → 按 1~2/4 档记「可能含广告」。
    "魔都资源": (1, 1080, 1.90),
    "丫丫资源": (0, 720, 0.73),
    "巨大资源": (0, 1080, 1.50),
    "暴风资源": (1, 1080, 1.48),
    "西瓜资源": (1, 1080, 1.08),
    "非凡资源": (1, 1080, 0.80),
    "360资源": (1, 1080, 1.11),
    "百度资源": (1, 720, 0.94),
    "U酷资源": (1, 360, 1.20),
    "无尽资源": (2, 720, 0.98),
    "红牛资源": (2, 1080, 0.14),
    "金鹰资源": (2, 1080, 0.06),
    "海豚资源": (2, 1080, 0.96),
    "速播资源": (2, 1080, 1.05),
}
AD_MARK = {0: "", 1: "(可能含广告)", 2: "(含广告)"}
# ★ 有过「图床占位」实绩的站(2026-12-01): 百度《钢铁侠》分片是 JPEG、母鸡《小丑》分片是 PNG,
#   清单看着完全正常, 只有拉首片看魔数才认得出来。这几家每次都复核一次, 其余只按扩展名判断。
IMAGE_RISK = {"百度资源", "母鸡资源"}


def _line_name(site):
    """线路显示名 = 采集站名 + 广告概率标注(片头广告烧录在画面里, 换线躲不掉, 只能提示)"""
    return str(site) + AD_MARK.get(SITE_Q.get(str(site), (1, 0, 9.0))[0], "")


def _ad(site):
    """广告档: 0=抽样未见 1=偶发/可能含 2=必含"""
    return SITE_Q.get(str(site), (1, 0, 9.0))[0]


def _qkey(site, ttfb):
    """线路排序键: 先按「干净→有广告」, 再按画质档, 最后按本次实测首包"""
    ad, hd, spd = SITE_Q.get(str(site), (1, 0, 9.0))
    return (ad, -hd, ttfb if ttfb is not None else 9.0, spd)


def _could_beat(cand, keep):
    """还没扫完的站, 是否**有可能**挤进前 KEEP_LINES 条(乐观假设它的首包为 0)

    早停判据: 只要还有一个站"有可能挤进来", 就不能收工, 否则会漏掉更好的线;
    全都挤不进来(广告档更脏 / 画质档更低)就立刻收, 不为它白等。
    """
    if len(keep) < KEEP_LINES:
        return True
    worst = max(keep, key=lambda x: _qkey(x["site"], x.get("ttfb")))
    return _qkey(cand["site"], 0) < _qkey(worst["site"], worst.get("ttfb"))


SITES = [
    # ---- 干净线(4 片采样未见广告) ----
    {"name": "母鸡资源", "host": "https://mujiziyuan00.com/api.php/provide/vod/", "backup": []},
    {"name": "魔都资源", "host": "https://www.mdzyapi.com/api.php/provide/vod/", "backup": []},
    {"name": "丫丫资源", "host": "https://api.yyzy-tv.vip/inc/apijson.php", "backup": []},
    {"name": "巨大资源", "host": "https://api.juliang.live/api/provide/vod", "backup": []},
    # ---- 偶发广告(12 片实测命中/可播 100% 的排前) ----
    {"name": "暴风资源", "host": "https://bfzy2.tv/api.php/provide/vod/", "backup": []},
    {"name": "非凡资源", "host": "https://api.ffzyapi.com/api.php/provide/vod/", "backup": ["http://ffzy.tv/api.php/provide/vod/"]},
    {"name": "360资源", "host": "https://360zy.com/api.php/provide/vod/", "backup": []},
    # ---- 低产排在本档末尾: 下面两家只在真没线时才轮得到扫描 ----
    {"name": "百度资源", "host": "https://api.apibdzy.com/api.php/provide/vod/", "backup": []},
    {"name": "U酷资源", "host": "https://api.ukuapi88.com/api.php/provide/vod/", "backup": []},
    # ---- 必含广告(片头 0~17s 博彩广告, 画质/速度好但脏, 只做兜底) ----
    {"name": "无尽资源", "host": "https://api.wujinapi.com/api.php/provide/vod/", "backup": []},
    {"name": "红牛资源", "host": "https://www.hongniuzy3.com/api.php/provide/vod/", "backup": ["https://hongniuzy2.com/api.php/provide/vod/"]},
    {"name": "金鹰资源", "host": "https://jinyingzy.com/api.php/provide/vod/", "backup": []},
    {"name": "海豚资源", "host": "https://hhzyapi.com/api.php/provide/vod/", "backup": []},
    {"name": "速播资源", "host": "https://subocj.com/api.php/provide/vod/", "backup": []},
]

OFFLINE_SITES = [
    {"name": "西瓜资源", "host": "https://xgzy.tv/api.php/provide/vod/", "reason": "片源CDN全域失连: svip.xgplay1~25.com 全部超时(198.13.23.x / 195.246.194.x), 12 片 0 可播(2026-12-01 13:40 复测, 当早 12:30 尚可播 1024x576)"},
    {"name": "爱奇艺资源", "host": "https://iqiyizyapi.com/api.php/provide/vod/", "reason": "假流: 首片是图床 PNG/JPEG(488KB), ffprobe 解不出视频(2026-12-01)"},
    {"name": "蘑菇资源", "host": "https://www.5o5k.com/api.php/provide/vod/", "reason": "搜索 5.9s + 多数线路指向腾讯/爱奇艺网页, 无可播 m3u8(2026-12-01)"},
    {"name": "麒麟资源", "host": "https://www.qlys.cc/api.php/provide/vod/", "reason": "电影 0 条命中 + 剧集给竖屏短剧版(720x1280), 片源错位(2026-12-01)"},
    {"name": "淘片资源", "host": "https://taopianapi.com/cjapi/mc/vod/json.html", "reason": "清单 404, 播放地址不可用(2026-12-01)"},
    {"name": "建安资源", "host": "http://154.219.117.232:9981/jacloudapi.php/provide/vod", "reason": "播放地址指向 v.qq.com/youku/iqiyi 网页, 需二次解析(2026-12-01)"},
    {"name": "创享资源", "host": "https://ys.cxkjg.cn/api/provide/vod/", "reason": "videolist 不返回 play_url, detail 也取不到(2026-12-01)"},
    {"name": "极速资源", "host": "https://jszyapi.com/api.php/provide/vod/", "reason": "禁 wd 搜索: ac=list 正常但带 wd 一律 403"},
    {"name": "新浪资源", "host": "https://api.xinlangapi.com/xinlangapi.php", "reason": "搜索 6s 超时(2026-12-01)"},
    {"name": "星球资源", "host": "http://www.ysxq.cc/api.php/provide/vod/", "reason": "搜索 9~10s 超时(2026-12-01)"},
    {"name": "最大资源", "host": "http://zuidazy.me/api.php/provide/vod/", "reason": "搜索词被忽略: 任何 wd 都返回同一份 20 条最新片(假搜索)"},
    {"name": "猫眼资源", "host": "https://api.maoyanapi.top/api.php/provide/vod/", "reason": "假线: 任何影片都返回同一 4 片/1335KB 占位清单(2026-12-01)"},
    {"name": "量子资源", "host": "https://cj.lziapi.com/api.php/provide/vod/from/lzm3u8/", "reason": "实测 28s 无返回(2026-12-01)"},
    {"name": "暴风资源2", "host": "https://bfzyapi.com/api.php/provide/vod/", "reason": "旧域名 14s 超时, 已迁 bfzy2.tv"},
    {"name": "电影天堂", "host": "http://caiji.dyttzyapi.com/api.php/provide/vod/", "reason": "实测 14s 无返回(2026-12-01)"},
    {"name": "爱旦资源", "host": "https://lovedan.net/api.php/provide/vod/", "reason": "返回 HTML 落地页(2026-12-01)"},
    {"name": "厂长资源", "host": "https://api.changzhang.tv/api.php/provide/vod/", "reason": "域名不通"},
    {"name": "闪电资源", "host": "https://xsd.sdzyapi.com/api.php/provide/vod/", "reason": "返回非JSON"},
    {"name": "索尼资源", "host": "https://suoniapi.com/api.php/provide/vod/", "reason": "搜索 6s 超时(2026-12-01)"},
    {"name": "牛牛资源", "host": "https://api.niuniuzy.me/api.php/provide/vod/", "reason": "返回「暂不支持搜索」"},
    {"name": "无尽资源2", "host": "https://api.wujinapi.net/api.php/provide/vod/", "reason": "禁 wd 搜索(403), 已换 .com"},
    {"name": "虎牙资源", "host": "https://www.huyaapi.com/api.php/provide/vod/", "reason": "禁 wd 搜索(403), 只放 ac=list"},
    {"name": "光速资源", "host": "https://api.guangsuapi.com/api.php/provide/vod/", "reason": "禁 wd 搜索(403), 只放 ac=list"},
    {"name": "OK资源", "host": "https://okzyw.cc/api.php/provide/vod/", "reason": "返回「暂不支持搜索」"},
    {"name": "第一资源", "host": "https://caiji.diyizy.net/api.php/provide/vod/", "reason": "返回「暂不支持搜索」"},
    {"name": "天涯资源", "host": "https://tyyszyapi.com/api.php/provide/vod", "reason": "返回「暂不支持搜索」"},
    {"name": "无水印资源", "host": "https://api.wsyzy.net/api.php/provide/vod", "reason": "返回「暂不支持搜索」"},
    {"name": "樱花资源", "host": "https://m3u8.apiyhzy.com/api.php/provide/vod/", "reason": "搜索超时(2026-12-01)"},
    {"name": "茅台资源", "host": "https://caiji.maotaizy.cc/api.php/provide/vod/", "reason": "搜索 0 条"},
    {"name": "零一资源", "host": "https://ww96.taiee.xyz/api.php/provide/vod/", "reason": "搜索 0 条(2026-12-01)"},
    {"name": "豆瓣资源", "host": "https://caiji.dbzy5.com/api.php/provide/vod", "reason": "Tunnel 连接失败"},
    {"name": "1080资源", "host": "https://api.1080zyku.com/api.php/provide/vod/", "reason": "仅XML无播放地址"},
]


# ★ 2026-12-01 14:52 按用户要求收口 tab: 只留「最新 / 热门 / 高分 × 电影·剧集」6 个,
#   其余类型与地区快捷 tab 全部下线 —— 它们都能在筛选面板里选到(类型=genre 组, 地区=region 组),
#   不再占一整行让用户横着翻。壳自己会在最左边补一个「首页」(推荐页), 不在这个列表里。
#   ★ 旧的 mv_gNN / tv_cn / tv_jpkr / tv_us 不再出现在 tab 上, 但 _discover 仍认这些 tid,
#     老收藏/旧链接点进来自动落到对应筛选, 不会报未知分类。
CLASSES = [
    {"type_id": "mv_new", "type_name": "最新电影"},
    {"type_id": "tv_new", "type_name": "最新剧集"},
    {"type_id": "mv_pop", "type_name": "热门电影"},
    {"type_id": "tv_pop", "type_name": "热门剧集"},
    {"type_id": "mv_top", "type_name": "高分电影"},
    {"type_id": "tv_top", "type_name": "高分剧集"},
]


def _norm(s):
    if not s:
        return ""
    t = html_lib.unescape(str(s)).lower()
    t = t.replace("（", "(").replace("）", ")").replace("：", ":").replace("　", " ")
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)|\【[^】]*\】", "", t)
    t = re.sub(r"第[一二三四五六七八九十\d]+季|season\s*\d+|s\d{1,2}", "", t)
    t = re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", t)
    return t


def _year(s):
    m = re.search(r"(19|20)\d{2}", str(s or ""))
    return int(m.group(0)) if m else 0


class Spider(BaseSpider):
    def __init__(self):
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "identity",
        }
        self.playHeaders = {
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        self.key = DEFAULT_KEY
        self._host = TMDB_HOSTS[0]
        self.sites = [dict(s) for s in SITES]
        self.imgSize = "w500"
        self.proxy = ""
        self.opener = None
        self._cache = {}
        self._lock = threading.Lock()
        self._last_err = ""
        self._site_state = {}
        self._cards = {}          # id -> (片名, 原名, 年份): 列表页预存, 详情页并行预搜用
        self.softWait = 3.2
        self.maxLines = 8
        self.probeLines = True
        self.workers = 10
        self.probeWait = 2.8
        self._scan_pool = ThreadPoolExecutor(max_workers=10)
        self._scan = {}
        # 播放页 → m3u8 直链 的短缓存(15 分钟), 避免同一集反复解析; sign 一般 2~24h 有效
        self._play_cache = {}
        self._play_ts = {}

    def getName(self):
        return "TMDB多线影视"

    def init(self, extend=""):
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "identity",
        }
        self.playHeaders = {
            "User-Agent": UA,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        self.key = DEFAULT_KEY
        self._host = TMDB_HOSTS[0]
        self.sites = [dict(s) for s in SITES]
        self.imgSize = "w500"
        self.proxy = ""
        self._cache = {}
        self._last_err = ""
        self._site_state = {}
        self._cards = {}          # id -> (片名, 原名, 年份): 列表页预存, 详情页并行预搜用
        self.softWait = 3.2
        self.maxLines = 8
        self.probeLines = True
        self.workers = 10
        self.probeWait = 2.8
        # 清单扫描与站点搜索并行(搜索出来一条就丢给扫描池), 详情页省 2s
        try:
            if getattr(self, "_scan_pool", None) is not None:
                self._scan_pool.shutdown(wait=False)
        except Exception:
            pass
        self._scan_pool = ThreadPoolExecutor(max_workers=10)
        self._scan = {}
        self._play_cache = {}
        self._play_ts = {}
        if isinstance(extend, dict):
            if extend.get("tmdb_key"):
                self.key = str(extend["tmdb_key"]).strip()
            if extend.get("img_size"):
                self.imgSize = str(extend["img_size"]).strip()
            if extend.get("workers"):
                try:
                    self.workers = max(2, int(extend["workers"]))
                except Exception:
                    pass
            if "probe" in extend:
                self.probeLines = bool(extend.get("probe"))
            if extend.get("max_lines"):
                try:
                    self.maxLines = max(1, int(extend["max_lines"]))
                except Exception:
                    pass
            if extend.get("proxy"):
                self.proxy = str(extend["proxy"]).strip().rstrip("/")
            raw = extend.get("sites")
            if isinstance(raw, list) and raw:
                got = []
                for it in raw:
                    if isinstance(it, dict) and it.get("host"):
                        got.append({
                            "name": str(it.get("name") or "采集源"),
                            "host": str(it["host"]).rstrip("/"),
                            "backup": [str(x).rstrip("/") for x in (it.get("backup") or [])],
                            "flag": str(it.get("flag") or "m3u8"),
                        })
                if got:
                    self.sites = got
            elif isinstance(raw, str) and raw.strip():
                got = []
                for line in raw.split(","):
                    line = line.strip()
                    if not line:
                        continue
                    parts = line.split("|")
                    got.append({
                        "name": parts[1] if len(parts) > 1 else "采集源",
                        "host": parts[0].rstrip("/"),
                        "backup": [],
                        "flag": "m3u8",
                    })
                if got:
                    self.sites = got
        elif extend and str(extend).strip().startswith("http"):
            self.proxy = str(extend).strip().rstrip("/")
        self._init_opener()

    def _init_opener(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        handlers = [urllib.request.HTTPSHandler(context=ctx)]
        p = self.proxy or os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
        if p:
            handlers.append(urllib.request.ProxyHandler({"http": p, "https": p}))
        self.opener = urllib.request.build_opener(*handlers)

    def getDependence(self):
        return []

    def _wrap(self, url):
        if self.proxy and url.startswith("http") and "tmdb.org" not in url:
            return self.proxy + "/" + url
        return url

    def _fetch(self, url, timeout=TIMEOUT):
        target = self._wrap(url)
        req = urllib.request.Request(target, headers=self.headers)
        try:
            with self.opener.open(req, timeout=timeout) as r:
                raw = r.read()
                if raw[:2] == b"\x1f\x8b":
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                return r.status, raw
        except urllib.error.HTTPError as e:
            body = b""
            try:
                body = e.read()[:2000]
            except Exception:
                pass
            self._last_err = "HTTP %s %s" % (e.code, url[:90])
            return e.code, body
        except Exception as e:
            self._last_err = "%s %s" % (type(e).__name__, url[:90])
            return 0, b""

    def _json(self, url, timeout=TIMEOUT):
        code, raw = self._fetch(url, timeout)
        if code and code >= 400:
            return None
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8", "ignore"))
        except Exception:
            self._last_err = "JSON解析失败 %s" % url[:90]
            return None

    def _hosts(self):
        cur = getattr(self, "_host", None)
        rest = [h for h in TMDB_HOSTS if h != cur]
        return ([cur] if cur else []) + rest

    def _tmdb(self, path, params=None, timeout=None):
        """主域名失败自动换域名(它们接口完全一致); 记住成功的那一个, 后续只打它"""
        p = {"api_key": self.key}
        if params:
            p.update(params)
        for i, host in enumerate(self._hosts()):
            to = (FAST_TIMEOUT if i == 0 else TIMEOUT) if timeout is None else timeout
            q = dict(p)
            q["language"] = "zh-CN"
            data = self._json(host + path + "?" + urllib.parse.urlencode(q), to)
            if data is None and not str(self._last_err).startswith("HTTP 4"):
                continue                      # 网络层失败: 直接换域名, 不在同一域名上重试英文
            if data is None:
                q["language"] = "en-US"
                data = self._json(host + path + "?" + urllib.parse.urlencode(q), to)
            if data is not None:
                self._host = host
                return data
        return None

    def _img(self, path, size=None):
        if not path:
            return ""
        p = str(path).strip()
        if p.startswith("http"):
            return p
        return "%s/%s%s" % (TMDB_IMG, size or self.imgSize, p)

    def _cached(self, key, ttl, fn):
        now = time.time()
        hit = self._cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        val = fn()
        if val:
            with self._lock:
                self._cache[key] = (now, val)
        return val

    def _discover(self, tid, page, sort_opt="", year="", flt=None):
        p = {"page": page, "include_adult": "false"}
        kind = "movie" if tid.startswith("mv") else "tv"
        sort = "popularity.desc"
        if tid.endswith("_new"):
            sort = "primary_release_date.desc" if kind == "movie" else "first_air_date.desc"
            p["vote_count.gte"] = "5"
        elif tid.endswith("_top"):
            sort = "vote_average.desc"
            p["vote_count.gte"] = "500" if kind == "movie" else "200"
        elif tid.endswith("_pop"):
            p["vote_count.gte"] = "30" if kind == "movie" else "10"
        elif tid == "tv_cn":
            p["with_origin_country"] = "CN"
            p["vote_count.gte"] = "5"
        elif tid == "tv_jpkr":
            p["with_origin_country"] = "JP|KR"
            p["vote_count.gte"] = "5"
        elif tid == "tv_us":
            p["with_origin_country"] = "US"
            p["vote_count.gte"] = "20"
        else:
            m = re.match(r"^(mv|tv)_g(\d+)$", tid)
            if m:
                p["with_genres"] = m.group(2)
                p["vote_count.gte"] = "20" if kind == "movie" else "5"
        # ★ 筛选面板: sort=pop/new/top 覆盖分类默认排序
        if sort_opt == "new":
            sort = "primary_release_date.desc" if kind == "movie" else "first_air_date.desc"
            p["vote_count.gte"] = "5"
        elif sort_opt == "top":
            sort = "vote_average.desc"
            p["vote_count.gte"] = "500" if kind == "movie" else "200"
        elif sort_opt == "pop":
            sort = "popularity.desc"
            p["vote_count.gte"] = "30" if kind == "movie" else "10"
        p["sort_by"] = sort
        # ★ 筛选面板: 年份(movie 用 primary_release_year, tv 用 first_air_date_year)
        if year and re.match(r"^\d{4}$", str(year)):
            p["primary_release_year" if kind == "movie" else "first_air_date_year"] = str(year)
        # ★ 2026-12-01 14:00 新增: 类型 / 发行日期区间 / 评分下限 / 原始语言
        #   (对齐 themoviedb.org 的筛选口径; 电影与剧集的日期字段名不同, 必须分开)
        f = flt or {}
        g = str(f.get("genre") or "")
        if g.isdigit():
            p["with_genres"] = g
        rt = str(f.get("rate") or "")
        if rt.isdigit():
            p["vote_average.gte"] = rt
            # 评分门槛一开, 投票数地板必须抬起来, 否则会冒出「1 人打 9 分」的冷门片
            floor = 50 if kind == "movie" else 30
            p["vote_count.gte"] = str(max(int(p.get("vote_count.gte") or 0), floor))
        # ★ 地区筛选(2026-12-01 14:52): 原「国产剧/日韩剧/欧美剧」tab 的替代入口
        #   TMDB 参数 with_origin_country, 多国用 | 隔开(=或); 顺手抬一点投票数地板, 免得一堆冷门片
        rg = str(f.get("region") or "")
        if rg:
            p["with_origin_country"] = rg
            p["vote_count.gte"] = str(max(int(p.get("vote_count.gte") or 0),
                                          10 if kind == "movie" else 5))
        lg = str(f.get("lang") or "")
        if lg:
            p["with_original_language"] = lg
        d = str(f.get("date") or "")
        if d and not (year and re.match(r"^\d{4}$", str(year))):
            dk = "primary_release_date" if kind == "movie" else "first_air_date"
            _y = time.gmtime().tm_year
            if d == "ytd":
                p[dk + ".gte"] = "%d-01-01" % _y
            elif d == "last":
                p[dk + ".gte"] = "%d-01-01" % (_y - 1)
                p[dk + ".lte"] = "%d-12-31" % (_y - 1)
            elif d == "y3":
                p[dk + ".gte"] = "%d-01-01" % (_y - 2)
            elif d == "old":
                p[dk + ".lte"] = "1999-12-31"
            elif re.match(r"^\d{4}s$", d):
                _a = int(d[:4])
                p[dk + ".gte"] = "%d-01-01" % _a
                p[dk + ".lte"] = "%d-12-31" % (_a + 9)
        return self._tmdb("/discover/" + kind, p)

    def _card(self, it, kind):
        if kind == "movie":
            title = it.get("title") or it.get("original_title") or ""
            date = it.get("release_date") or ""
        else:
            title = it.get("name") or it.get("original_name") or ""
            date = it.get("first_air_date") or ""
        vote = it.get("vote_average") or 0
        try:
            vote = round(float(vote), 1)
        except Exception:
            vote = 0
        prefix = "m" if kind == "movie" else "t"
        remark = "⭐%s" % vote if vote else "暂无评分"
        _vid = "%s%s" % (prefix, it.get("id"))
        # ★2026-12-02: 列表页的片名先存一份 —— 详情页要用它**并行**发起采集站搜索,
        #   把「TMDB 接口 1.1~1.5s」和「采集站搜索 2~3.4s」叠在一起跑(见 detailContent)。
        try:
            if title:
                self._cards[_vid] = (title, it.get("original_title") or it.get("original_name") or "",
                                     date[:4])
                if len(self._cards) > 400:
                    for _k in list(self._cards)[:100]:
                        self._cards.pop(_k, None)
        except Exception:
            pass
        return {
            "vod_id": _vid,
            "vod_name": title,
            "vod_pic": self._img(it.get("poster_path")),
            "vod_remarks": remark,
            "vod_year": date[:4],
            "vod_actor": "",
            "vod_content": (it.get("overview") or "").strip(),
        }

    def homeContent(self, filter=False):
        classes = [dict(c) for c in CLASSES]
        flt = {}
        if filter:
            for c in classes:
                kind = "mv" if c["type_id"].startswith("mv") else "tv"
                # 深拷贝: 壳会改这份 filters, 共用同一份会把别的分类也改掉
                flt[c["type_id"]] = [dict(f, value=[dict(v) for v in f["value"]])
                                     for f in FILTERS[kind]]
        return {"class": classes, "filters": flt}

    def homeVideoContent(self):
        return self.categoryContent("mv_new", 1, None, None)

    def categoryContent(self, tid="", page=None, filter=None, ext=None, pg=None, extend=None, **kw):
        if pg is not None:
            page = pg
        tid = (tid or "").strip() or "mv_pop"
        try:
            pn = max(int(page or 1), 1)
        except Exception:
            pn = 1
        ext = extend if isinstance(extend, dict) else ext
        if isinstance(ext, str):
            try:
                ext = json.loads(ext or "{}")
            except Exception:
                ext = {}
        if not isinstance(ext, dict):
            ext = {}
        srt = str(ext.get("sort") or "").strip()
        yr = str(ext.get("year") or "").strip()          # 旧参数: 精确年份, 保留兼容
        if srt in ("全部", "默认"):
            srt = ""
        if yr == "全部":
            yr = ""
        flt = {k: str(ext.get(k) or "").strip() for k in ("genre", "region", "date", "rate", "lang")}
        for k in list(flt):
            if flt[k] in ("全部", ""):
                flt[k] = ""
        try:
            if not re.match(r"^(mv|tv)_[a-z0-9]+$", tid):
                return {"list": [self._diag("未知分类", tid, "")], "page": pn,
                        "pagecount": 1, "limit": PAGE_SIZE, "total": 1}
            data = self._discover(tid, pn, srt, yr, flt)
            if not data or not isinstance(data, dict):
                return {"list": [self._diag("TMDB 无返回", tid, self._last_err)], "page": pn,
                        "pagecount": pn, "limit": PAGE_SIZE, "total": 1}
            kind = "movie" if tid.startswith("mv") else "tv"
            items = [self._card(x, kind) for x in (data.get("results") or [])]
            items = [x for x in items if x["vod_name"]]
            total = int(data.get("total_results") or 0)
            pages = int(data.get("total_pages") or pn)
            if pages > 500:
                pages = 500
            if not items:
                return {"list": [self._diag("该分类无结果", tid, "第%d页" % pn)], "page": pn,
                        "pagecount": pn, "limit": PAGE_SIZE, "total": 1}
            return {"list": items, "page": pn, "pagecount": pages,
                    "limit": PAGE_SIZE, "total": total}
        except Exception as e:
            return {"list": [self._diag("分类异常", tid, str(e)[:60])], "page": pn,
                    "pagecount": pn, "limit": PAGE_SIZE, "total": 1}

    def _diag(self, title, tid, msg):
        return {
            "vod_id": "diag",
            "vod_name": "[诊断] %s" % title,
            "vod_pic": "",
            "vod_remarks": "分类%s | %s" % (tid, msg or "无详情"),
        }

    def _clean_url(self, u):
        u = str(u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            u = "https:" + u
        if not u.startswith("http"):
            return ""
        return urllib.parse.quote(u, safe=":/?&=%#@!$'()*+,;~[]")

    def _api(self, prefix, wd):
        base = str(prefix).split("?")[0].rstrip("/")
        q = urllib.parse.quote(str(wd))
        t0 = time.time()
        data = self._json("%s?ac=videolist&wd=%s" % (base, q), 5)
        if isinstance(data, dict):
            return data.get("list") or []
        # ★ 死站/慢站: 首包就要拖满 5s 的, 别再拿另一个 ac 重试一次(原来会白等 7+7=14s)
        if time.time() - t0 >= 4.0:
            return []
        data = self._json("%s?ac=detail&wd=%s" % (base, q), 5)
        if isinstance(data, dict):
            return data.get("list") or []
        return []

    def _site_query(self, site, wd):
        lst = self._api(site["host"], wd)
        if lst:
            return lst
        for h in (site.get("backup") or []):
            if not h:
                continue
            lst = self._api(h, wd)
            if lst:
                return lst
        return []

    def _pick_eps(self, item, site):
        froms = str(item.get("vod_play_from") or "").split("$$$")
        groups = str(item.get("vod_play_url") or "").split("$$$")
        best = ""
        best_score = -1
        for i, f in enumerate(froms):
            if i >= len(groups):
                continue
            g = groups[i]
            eps = [x for x in g.split("#") if "$" in x]
            if not eps:
                continue
            score = len(eps)
            if "m3u8" in f.lower():
                score += 1000
            if score > best_score:
                best_score = score
                best = g
        if not best and groups:
            best = groups[0]
        out = []
        for part in [x for x in best.split("#") if "$" in x]:
            name, _, url = part.partition("$")
            cu = self._clean_url(url)
            if cu:
                out.append((name.strip() or "正片", cu))
        return out

    def _score(self, want, want2, year, item):
        name = str(item.get("vod_name") or "")
        n = _norm(name)
        if not n:
            return -1
        a = _norm(want)
        b = _norm(want2) if want2 else ""
        year2 = _year(item.get("vod_year")) or _year(name) or _year(item.get("vod_pubdate"))
        s = -1
        if a and n == a:
            s = 100
        elif b and n == b:
            s = 95
        elif a and (a in n or n in a) and min(len(a), len(n)) >= 2:
            s = 60
        elif b and (b in n or n in b) and min(len(b), len(n)) >= 2:
            s = 55
        if s < 0:
            return -1
        if year and year2:
            d = abs(year - year2)
            if d == 0:
                s += 30
            elif d == 1:
                s += 12
            elif d <= 2:
                s += 2
            else:
                s -= 25
        elif year and not year2:
            s -= 3
        return s

    def _search_one(self, site, wd, want0, want1, year):
        lst = self._site_query(site, wd)
        scored = []
        for it in lst:
            sc = self._score(want0, want1, year, it)
            if sc >= 40:
                scored.append((sc, it))
        if not scored:
            return None
        scored.sort(key=lambda x: -x[0])
        best = None
        for sc, it in scored[:3]:
            eps = self._pick_eps(it, site)
            if not eps:
                continue
            if best is None or sc > best["score"]:
                best = {"score": sc, "eps": eps, "name": it.get("vod_name")}
        if not best:
            return None
        return {
            "site": site["name"],
            "eps": best["eps"],
            "score": best["score"],
            "title": best["name"],
        }

    def _run_batch(self, batch, wd, want0, want1, year, wait, out, tag):
        """并行搜索一批站点, 命中即收

        ★ 2026-12-01 13:20 改掉「拿时间当闸门」的旧做法:
          旧版收工条件是「命中>=5 且 已过 2.8s」+ finally 把所有没跑完的站一律标「超时」。
          问题有两个: ① 干净线够不够 3 条本来是可以**确定**的事, 却靠秒表猜;
          ② 秒表一到就把在跑的站全打成「超时」, 连它到底慢不慢都没看, 诊断串从此不可信。
          新做法: 干净站(ad=0)是第一批提交的, 它们**全部表态**(命中/无匹配)后,
          「够不够 3 条」就定了 —— 够就立刻收工(广告站反正要被 _cull 剔掉),
          不够才继续等 ad=1 的站补位。等待本身仍受 wait 约束, 但**不再用超时去卡决策**。
          收工时还会顺手捡回「已经跑完但没轮到迭代」的结果, 不白丢。
        """
        if not batch or not wd:
            return []
        ex = ThreadPoolExecutor(max_workers=min(self.workers, max(1, len(batch))))
        futs = {ex.submit(self._search_one, s, wd, want0, want1, year): s for s in batch}
        clean_left = set(s["name"] for s in batch if _ad(s["name"]) == 0)
        rest = []
        stop = ""          # ""=正常跑完 / "cull"=裁剪已满足主动收工
        try:
            for f in as_completed(futs, timeout=wait):
                s = futs[f]
                clean_left.discard(s["name"])
                try:
                    r = f.result()
                except Exception:
                    self._site_state[s["name"]] = "异常"
                    continue
                if r:
                    self._site_state[s["name"]] = tag
                    out.append(r)
                    # ★ 一查到就立刻丢给扫描池, 跟后面的站点搜索并行跑(不等全部搜完)
                    if self.probeLines:
                        try:
                            self._scan[r["site"]] = (id(r), self._scan_pool.submit(self._line_quick, r))
                        except Exception:
                            pass
                else:
                    self._site_state[s["name"]] = "无匹配"
                if len(out) >= self.maxLines:
                    break
                # ③ 干净线已够 KEEP_LINES 条 → 广告线必被剔, 后面一个站都不用等
                if len([x for x in out if _ad(x["site"]) == 0]) >= KEEP_LINES:
                    stop = "cull"
                    break
                # 干净站全部表态但不够 3 条 → 只能靠 ad=1 补位; 补够就收, 不必等必含广告的站
                if not clean_left and len([x for x in out if _ad(x["site"]) <= 1]) >= KEEP_LINES:
                    stop = "cull"
                    break
        except Exception:
            pass
        finally:
            # ★ 收工后把「已经跑完、只是没轮到迭代」的结果捡回来(不额外等一个字节)
            if stop:
                for f, s in futs.items():
                    if self._site_state.get(s["name"]) in (tag, "无匹配", "异常"):
                        continue
                    if not f.done() or f.cancelled():
                        continue
                    try:
                        r = f.result(timeout=0)
                    except Exception:
                        r = None
                    if not r:
                        self._site_state[s["name"]] = "无匹配"
                        continue
                    self._site_state[s["name"]] = tag
                    out.append(r)
                    if self.probeLines:
                        try:
                            self._scan[r["site"]] = (id(r), self._scan_pool.submit(self._line_quick, r))
                        except Exception:
                            pass
            for f, s in futs.items():
                if self._site_state.get(s["name"]) in (tag, "无匹配", "异常"):
                    continue
                if stop:
                    # 我们主动不等, 不是它慢 —— 别把它记成「超时」
                    self._site_state[s["name"]] = "未等"
                else:
                    self._site_state[s["name"]] = "超时"
                    rest.append(s)
            ex.shutdown(wait=False)
        return rest

    def _search_sites(self, wants, year):
        out = []
        if not wants:
            return out
        want0 = wants[0]
        want1 = wants[1] if len(wants) > 1 else ""
        _t0 = time.time()
        rest = self._run_batch(self.sites, wants[0], want0, want1, year, self.softWait, out, "命中")
        if not out and len(wants) > 1:
            # ★2026-12-02: 原名补搜原为固定 12 站 × 3.0s。对「全未命中」的片这是纯白等 ——
            #   而且这批片正是要点自动换源的。改成总预算收口: 只打 8 站、最多 2.0s,
            #   预算用完立刻返回空, 让壳尽早换源, 不再拖到 7s。
            _left = SEARCH_BUDGET - (time.time() - _t0)
            if _left > 0.6:
                alt = (rest or self.sites)[:8]
                self._run_batch(alt, wants[1], want0, want1, year, min(2.0, _left), out, "原名命中")
        rank = {}
        for i, it in enumerate(self.sites):
            rank[it["name"]] = i
        out.sort(key=lambda x: (rank.get(x["site"], 99), -x["score"]))
        return out

    def _pull(self, u, timeout=4, limit=400000):
        try:
            req = urllib.request.Request(u, headers=self.headers)
            with self.opener.open(req, timeout=timeout) as r:
                if r.status not in (200, 206):
                    return r.status, b""
                return r.status, r.read(limit)
        except urllib.error.HTTPError as e:
            return e.code, b""
        except Exception:
            return 0, b""

    def _line_ok(self, h):
        try:
            u = h["eps"][0][1]
            t0 = time.time()
            code, raw = self._pull(u, 4, 8192)
            h["ttfb"] = round(time.time() - t0, 2)
            if code != 200 or not raw or b"#EXTM3U" not in raw[:400]:
                return False
            text = raw.decode("utf-8", "ignore")
            segs = [x.strip() for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]
            h["segs"] = len(segs)
            # ★ 少于 MIN_SEGS 片的一律当假线: 实测猫眼/丫丫/360/U酷 这类站点对任何影片都吐
            #   1~4 片的清单(36~133KB), 壳点开就是长时间黑屏; 真线清单是 285~1850 片
            if len(segs) < MIN_SEGS:
                return False
            first = urllib.parse.urljoin(u, segs[0])
            c2, raw2 = self._pull(first, 4, 8192)
            if c2 not in (200, 206) or not raw2:
                return False
            if b"#EXTM3U" not in raw2[:400]:
                return True
            t2 = raw2.decode("utf-8", "ignore")
            segs2 = [x.strip() for x in t2.splitlines() if x.strip() and not x.strip().startswith("#")]
            if not segs2:
                return False
            c3, raw3 = self._pull(urllib.parse.urljoin(first, segs2[0]), 2, 2048)
            return c3 in (200, 206) and bool(raw3)
        except Exception:
            return False

    def _resolve_play(self, u):
        """播放页 → m3u8 直链

        2026-12-01 实测: 红牛/海豚/速播/西瓜 给的是 /play/<id> 网页, 优酷系给 /share/<hash>,
        直接当媒体流拉会拿到 1.3KB HTML 被判死(之前这几个站一直被误杀)。规律:
          /play/<id>  → /play/<id>/index.m3u8  (直接拼, 1 次请求)
          /share/<x>  → 页面里 var main / 第一个 .m3u8
        """
        u = str(u or "").strip()
        low = u.lower()
        if ".m3u8" in low:
            return u
        if "/play/" in low:
            cand = u.rstrip("/") + "/index.m3u8"
            code, raw = self._pull(cand, 3, 8192)
            if code in (200, 206) and b"#EXTM3U" in (raw or b"")[:400]:
                return cand
        code, raw = self._pull(u, 4, 200000)
        if code not in (200, 206) or not raw:
            return ""
        t = raw.decode("utf-8", "ignore")
        m = re.search(r'var\s+main\s*=\s*["\']([^"\']+\.m3u8[^"\']*)["\']', t)
        if m:
            return urllib.parse.urljoin(u, m.group(1))
        cs = [x for x in re.findall(r'["\']([^"\']{4,300}?\.m3u8[^"\']*)["\']', t)
              if "/hls/" not in x]
        if not cs:
            cs = re.findall(r'["\']([^"\']{4,300}?\.m3u8[^"\']*)["\']', t)
        return urllib.parse.urljoin(u, cs[0]) if cs else ""

    def _seg_real(self, base, seg):
        """首片真伪: 拉前 4 字节, 图片魔数(JPEG/PNG/GIF/BMP)一律当「图床占位」判假

        2026-12-01 13:45 实测 百度资源《钢铁侠》: 清单 561 片、每片 #EXTINF:2.0, 看着完全正常,
        但分片叫 index0.jpeg 且**内容真的是 JPEG**(ffd8ff) —— 光看清单/扩展名永远判不出来,
        壳点开就是一张图停在那儿。同类商品在爱奇艺资源(#97 已弃)上出现过。
        返回: True=有视频味 / False=确认是图或分片已 404 / 拉不到但没证据 → 放行
        """
        u = urllib.parse.urljoin(base, seg)
        code, raw = self._pull(u, 4, 4096)
        if code == 0:
            return True            # 超时/连接失败: 没证据, 不当假线(宁可放过)
        if code not in (200, 206) or not raw:
            return False           # 明确 404/403: 分片根本不存在, 这就是死线
        m = raw[:4]
        if m[:3] == b"\xff\xd8\xff" or m[:4] == b"\x89PNG" or m[:3] == b"GIF" or m[:2] == b"BM":
            return False
        return True

    def _line_quick(self, h):
        """判活: 解析播放页 → 拉清单 → 数真分片(>= MIN_SEGS 才算真线), 记录首包

        清单形态有三种, 都要认:
          媒体清单(分片 .ts)   → 直接数
          master(RESOLUTION)   → 跟 variant
          分集索引(每集一个 .m3u8) → 跟第一集(魔都/西瓜/麒麟都是这种)
        """
        try:
            t0 = time.time()
            real = self._resolve_play(h["eps"][0][1])
            if not real:
                h["segs"] = 0
                return False
            h["real"] = real
            code, raw = self._pull(real, 3, 60000)
            h["ttfb"] = round(time.time() - t0, 2)
            if code not in (200, 206) or not raw or b"#EXTM3U" not in raw[:400]:
                h["segs"] = 0
                return False
            text = raw.decode("utf-8", "ignore")
            rows = [x.strip() for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]
            subs = [x for x in rows if ".m3u8" in x]
            plain = [x for x in rows if ".m3u8" not in x]
            if subs and not plain:
                h["segs"] = len(subs)
                var = urllib.parse.urljoin(real, subs[0])
                c2, raw2 = self._pull(var, 3, 60000)
                if c2 in (200, 206) and raw2 and b"#EXTM3U" in raw2[:400]:
                    t2 = raw2.decode("utf-8", "ignore")
                    s2 = [x.strip() for x in t2.splitlines()
                          if x.strip() and not x.strip().startswith("#")]
                    n2 = len([x for x in s2 if ".m3u8" not in x])
                    if n2:
                        h["segs"] = n2
                        h["seg"] = urllib.parse.urljoin(var, s2[0])   # 首片留给 _reorder 复核
                return h["segs"] >= MIN_SEGS
            h["segs"] = len(plain)
            if h["segs"] >= MIN_SEGS:
                h["seg"] = urllib.parse.urljoin(real, plain[0])
            return h["segs"] >= MIN_SEGS
        except Exception:
            return False

    def _ok_within(self, h, sec):
        """带硬预算的单条探活(py3.8 无 ThreadPoolExecutor.shutdown(cancel_futures))"""
        ex = ThreadPoolExecutor(max_workers=1)
        try:
            f = ex.submit(self._line_quick, h)
            try:
                return bool(f.result(timeout=sec))
            except Exception:
                return False
        finally:
            ex.shutdown(wait=False)

    def _cull(self, real, unknown=None):
        """★ 分层裁剪(2026-12-01 13:00 用户三条要求落地)

        1) 最少保留 2 条可播线(实在只有 1 条就留 1 条, 不能凭空造)
        2) 可播线超过 2 条时, 必含广告(ad=2)的一律不取 —— 宁可少留也不给用户垫背
        3) 干净线(ad=0)够 3 条时, 「可能含广告」(ad=1)也一并删干净

        阶梯: ad=0 先填到 KEEP_LINES → 不足用 ad=1 补到 KEEP_LINES
              → ad=2 仅在总数不到 MIN_KEEP 时补到 MIN_KEEP, 绝不超过 MIN_KEEP
        调用前 real 已按 _qkey 排好序, 所以同档内仍是「高清→首包快」优先。
        """
        keep = []
        for ad in (0, 1, 2):
            pool = [h for h in real if _ad(h["site"]) == ad]
            if not pool:
                continue
            if ad == 2:
                if len(keep) < MIN_KEEP:
                    keep.extend(pool[:MIN_KEEP - len(keep)])
                break
            keep.extend(pool[:max(0, KEEP_LINES - len(keep))])
            if len(keep) >= KEEP_LINES:
                break
        # 可播线不够最少数 → 用「扫描超时/未扫到」的兜底(没证据说它死), 但仍不补假线
        if len(keep) < MIN_KEEP and unknown:
            keep.extend(unknown[:MIN_KEEP - len(keep)])
        return keep

    def _verify_segments(self, real):
        """首片魔数复核: 只验「准备留下的那几条」, 图床占位直接剔掉

        2026-12-01 实测: 百度资源《钢铁侠》561 片清单、分片真是 JPEG(ffd8ff);
        母鸡资源《小丑》首片是 PNG(89504e47) —— 清单再像真的也播不出画面。
        ★ 这一步刻意从 _line_quick 挪到这里: 放扫描阶段等于给 8 个候选**每条**加一次请求,
          把探测从 2.8s 拖到 4.6s; 挪到裁剪前只验 3~5 条且并行, 总代价 ~0.6s。
        """
        if not real:
            return real
        # 只验可疑对象: 分片名像图(.jpg/.png/.gif/...) 或该站抓过图床占位史
        # 实测 90% 的片这两条都不沾, 一次请求都不用发, 不拖慢详情
        def _suspect(h):
            u = str(h.get("seg") or "").lower()
            if not u:
                return False
            if re.search(r"\.(jpe?g|png|gif|bmp|webp)(\?|$)", u):
                return True
            return str(h.get("site")) in IMAGE_RISK
        cands = [h for h in real[:KEEP_LINES + 2] if _suspect(h)]
        if not cands:
            return real
        try:
            pend = {self._scan_pool.submit(self._seg_real, "", h["seg"]): h for h in cands}
        except Exception:
            return real
        bad = set()
        deadline = time.time() + 1.6
        while pend:
            left = deadline - time.time()
            if left <= 0:
                break
            done, _ = wait(list(pend.keys()), timeout=left, return_when=FIRST_COMPLETED)
            if not done:
                break
            for f in done:
                h = pend.pop(f, None)
                if h is None:
                    continue
                try:
                    if f.result() is False:
                        bad.add(id(h))
                except Exception:
                    pass          # 复核抛异常 → 没证据, 放行
        if not bad:
            return real
        return [h for h in real if id(h) not in bad]

    def _reorder(self, hits):
        """收拢并行扫描结果: 剔除假线(清单 < MIN_SEGS 片) + 按质量排序 + 分层裁剪

        2026-12-01 改①: 原来「首条探通就原样返回」的早退会把 1~4 片的假线留在列表里,
        用户点到第 2 条就长时间黑屏; 清单扫描在 _run_batch 里已随搜索并行启动。

        2026-12-01 改②(本次): 旧实现按 head 顺序逐个 `result(timeout=剩余预算)` **串行等**,
        实测被一个慢站卡死 —— 母鸡 2.10s / 丫丫 2.85s 恰好排在第 1 位, 后面几个早就扫完了
        却要跟着一起等, 详情凭空多 2~3s。改成 `wait(FIRST_COMPLETED)` 谁先完谁先进,
        并加「再等也没用」的判据: 已确认 KEEP_LINES 条, 且剩下未扫的站**即使首包为 0**
        也挤不进前 KEEP_LINES → 立刻收, 不再为慢站和必含广告的站陪跑。
        """
        if not hits or not self.probeLines or len(hits) < 2:
            return hits
        head = hits[:self.maxLines]
        real, unknown, fake = [], [], []
        pend = {}                          # future -> hit
        for h in head:
            ent = self._scan.get(h["site"])
            if not ent or ent[0] != id(h):
                unknown.append(h)          # 没扫过(不该发生) → 当未知, 排在真线后
                continue
            fut = ent[1]
            if fut.done():
                try:
                    (real if fut.result() is True else fake).append(h)
                except Exception:
                    unknown.append(h)
            else:
                pend[fut] = h
        # 两段式预算: 已够 KEEP_LINES 条时只等到 soft(不陪慢站); 还没凑够才放宽到 hard
        # (实测 丫丫 的 share 解析要 2.85s, 卡在 probeWait=2.8 上就会把第 3 条线判成「未知」)
        now = time.time()
        soft = now + max(1.0, self.probeWait)
        hard = now + max(1.4, self.probeWait + 1.2)
        while pend:
            # ★ 早停: 已够 KEEP_LINES 条, 且剩下的即使首包为 0 也挤不进前 KEEP_LINES
            #   (ad 更脏 / 画质档更低 的站, 扫描结果再快也改变不了取舍)
            if len(real) >= KEEP_LINES and not any(_could_beat(h, real) for h in pend.values()):
                break
            left = (soft if len(real) >= KEEP_LINES else hard) - time.time()
            if left <= 0:
                break
            done, _ = wait(list(pend.keys()), timeout=left, return_when=FIRST_COMPLETED)
            if not done:
                break
            for f in done:
                h = pend.pop(f, None)
                if h is None:
                    continue
                try:
                    (real if f.result() is True else fake).append(h)
                except Exception:
                    unknown.append(h)      # 扫抛异常 → 不当死线
        unknown.extend(pend.values())      # 还没扫完的 → 当未知, 只在不够数时兜底
        # ★ 排序口径(2026-12-01 用户要求): 无水印广告 → 高清 → 能快速播
        #   广告是片头烧录的, 换线躲不掉, 只能把干净的放前面、脏的垫底并在名字上标注
        real.sort(key=lambda x: _qkey(x["site"], x.get("ttfb")))
        real = self._verify_segments(real)      # 首片魔数复核(图床占位剔掉)
        unknown.sort(key=lambda x: _qkey(x["site"], x.get("ttfb")))
        fake.sort(key=lambda x: (_qkey(x["site"], None), -x["score"]))
        keep = self._cull(real, unknown)
        # 一条可播线都没有才兜底放假线, 否则假线只会让用户点开黑屏
        if not keep:
            return fake[:MIN_KEEP] or unknown[:MIN_KEEP]
        return keep

    def detailContent(self, ids):
        raw = ""
        if isinstance(ids, (list, tuple)) and ids:
            raw = str(ids[0])
        elif ids:
            raw = str(ids)
        raw = raw.strip().split("?")[0]
        m = re.match(r"^([mt])(\d+)$", raw)
        if not m:
            # ★2026-12-02: vod_play_from 留空 —— 带假线路时壳会拿空地址去试播再失败,
            #   白白多等 3~8 秒才换源; 留空则壳立刻判定无源并换源。
            return {"list": [{"vod_id": raw or "x", "vod_name": "[诊断] 无法识别的ID",
                              "vod_play_from": "", "vod_play_url": "",
                              "vod_remarks": "无法识别·建议换源",
                              "vod_content": "详情ID应为 m<数字> 或 t<数字>，收到：%s" % raw}]}
        kind = "movie" if m.group(1) == "m" else "tv"
        mid = m.group(2)
        cache_key = "d:%s:%s" % (kind, mid)
        hit = self._cache.get(cache_key)
        if hit:
            # ★2026-12-02: 空线路结果只缓存 120s。采集站偶尔会集体打嗝, 若按 30 分钟缓存,
            #   这部片会长时间一直显示「暂无线路」; 有线路的结果仍缓存 30 分钟。
            _ttl = 1800 if (hit[1].get("vod_play_from") or "") else 120
            if time.time() - hit[0] < _ttl:
                return {"list": [dict(hit[1])]}

        # ★2026-12-02 并行提速: 列表页已经存过片名(_cards) → 采集站搜索**立刻**开跑,
        #   与 TMDB 接口请求并发。原本是串行(接口 1.1~1.5s + 搜索 2~3.4s),
        #   实测详情总耗时 7~9s → 6~7.5s。片名对不上时丢弃预搜结果, 走原路径, 不影响结果。
        _pre = None
        _pre_key = None
        _card = (getattr(self, "_cards", None) or {}).get(raw)
        if _card and _card[0]:
            _cw = [x for x in dict.fromkeys([str(_card[0]).strip(), str(_card[1] or "").strip()]) if x]
            _cy = int(_card[2]) if str(_card[2] or "").isdigit() else 0
            try:
                _pre = ThreadPoolExecutor(max_workers=1).submit(self._search_sites, _cw, _cy)
                _pre_key = _cw[0]
            except Exception:
                _pre = None

        info = self._tmdb("/%s/%s" % (kind, mid), {"append_to_response": "credits"})
        if not info or not isinstance(info, dict):
            return {"list": [{"vod_id": raw, "vod_name": "[诊断] TMDB 详情失败",
                              "vod_play_from": "", "vod_play_url": "",
                              "vod_remarks": "详情失败·建议换源",
                              "vod_content": "键 %s | err %s" % (self.key[:6] + "***", self._last_err)}]}

        if kind == "movie":
            title = info.get("title") or info.get("original_title") or ""
            orig = info.get("original_title") or ""
            date = info.get("release_date") or ""
            runtime = info.get("runtime") or 0
            seasons = 0
        else:
            title = info.get("name") or info.get("original_name") or ""
            orig = info.get("original_name") or ""
            date = info.get("first_air_date") or ""
            runtime = (info.get("episode_run_time") or [0])[0] if info.get("episode_run_time") else 0
            seasons = info.get("number_of_seasons") or 0

        year = _year(date)
        overview = (info.get("overview") or "").strip()
        credits = info.get("credits") or {}
        cast = credits.get("cast") or []
        crew = credits.get("crew") or []
        actors = []
        for c in cast[:12]:
            nm = c.get("name") or ""
            role = c.get("character") or ""
            if nm:
                actors.append("%s(%s)" % (nm, role) if role else nm)
        directors = [c.get("name") for c in crew if c.get("job") == "Director" and c.get("name")]
        directors = list(dict.fromkeys(directors))[:3]
        genres = [g.get("name") for g in (info.get("genres") or []) if g.get("name")]
        countries = [c.get("name") for c in (info.get("production_countries") or []) if c.get("name")]
        if not countries:
            countries = [str(x) for x in (info.get("origin_country") or [])]
        langs = [l.get("name") for l in (info.get("spoken_languages") or []) if l.get("name")]
        vote = info.get("vote_average") or 0
        try:
            vote = round(float(vote), 1)
        except Exception:
            vote = 0
        votes = info.get("vote_count") or 0

        wants = [title, orig]
        wants = [w for w in dict.fromkeys([str(x).strip() for x in wants if x]) if w]
        hits = None
        if _pre is not None and _pre_key == wants[0]:
            try:                        # 预搜已经在跑(通常此刻已完成), 直接取, 省一段串行等待
                hits = _pre.result(timeout=12)
            except Exception:
                hits = None
        if hits is None:
            hits = self._search_sites(wants, year)
        hits = self._reorder(hits)

        play_from = []
        play_url = []
        for h in hits:
            eps = h["eps"]
            play_from.append(_line_name(h["site"]))
            play_url.append("#".join("%s$%s" % (n, u) for n, u in eps))

        _no_line = not play_from
        if _no_line:
            # ★2026-12-02: **不再造假线**。旧版返回一条名为「无可用线路」、地址为「诊断$」的
            #   线路, 壳会把它当真线路去试播 → 播放器报错 3~8 秒后才肯自动换源, 用户干等。
            #   现在 vod_play_from 留空 → 壳直接判定「无源」并**立刻**触发自动换源。
            state = " ".join("%s:%s" % (k, v) for k, v in list(self._site_state.items())[:6])
            # ★2026-12-02 #118: 无线路片也带评分 —— vote 已在手边(TMDB 详情接口本来就取了),
            #   零额外请求。旧版无源时备注被「暂无线路」独占, 用户看不出这是什么片/值不值得换源。
            #   有评分时拼在提示后; votes<MIN_VOTES(30) 的冷门片按 #118 地板不写, 只留提示。
            remark_note = ("暂无线路·建议换源 · ⭐%s(TMDB)" % vote) if (vote and votes >= 30) \
                else "暂无线路·建议换源"
        else:
            remark_note = "⭐%s" % vote if vote else "已匹配"

        content_parts = []
        if overview:
            content_parts.append(overview)
        meta = []
        if genres:
            meta.append("类型：" + "/".join(genres))
        if year:
            meta.append("年份：%d" % year)
        if countries:
            meta.append("地区：" + "/".join(countries[:3]))
        if directors:
            meta.append("导演：" + "/".join(directors))
        if actors:
            meta.append("主演：" + "、".join(actors[:6]))
        if runtime:
            meta.append("片长：%d分钟" % runtime)
        if seasons:
            meta.append("季数：%d" % seasons)
        if votes:
            meta.append("TMDB评分：%s（%d人）" % (vote, votes))
        # 数据来源标注: 元数据(标题/简介/海报/评分/演职员)全部取自 TMDB 官网
        meta.append("数据来源：TMDB 官网 %s" % TMDB_SITE)
        if hits:
            _n0 = len([h for h in hits if _ad(h["site"]) == 0])
            _n1 = len([h for h in hits if _ad(h["site"]) == 1])
            _n2 = len([h for h in hits if _ad(h["site"]) == 2])
            meta.append("可用线路(%d条)：" % len(hits) + "、".join(
                "%s(%d集)" % (_line_name(h["site"]), len(h["eps"])) for h in hits))
            meta.append("线路构成：干净 %d / 可能含广告 %d / 含广告 %d"
                        "（最多保留 %d 条；干净线够 %d 条时广告线已全部剔除）"
                        % (_n0, _n1, _n2, KEEP_LINES, KEEP_LINES))
            meta.append("建议优先尝试：" + _line_name(hits[0]["site"]) + "（已排在其他线路之前）")
            meta.append("线路说明：名称带「含广告」的片源，片头 0~17 秒是烧录在画面里的博彩广告"
                        "（换线躲不掉、adblock 也去不掉）；带「可能含广告」的是多片抽样偶发；"
                        "未标注的抽样未见广告。正片画面均无角标水印。")
        if content_parts or meta:
            content = "\n".join(content_parts + meta)
        else:
            content = "TMDB 无简介"
        if _no_line:
            # 诊断信息放简介里, 不再占用一条假线路
            _tip = "【全部采集站均未命中，本片暂无播放源，建议点「换源」观看】"
            _st = " ".join("%s:%s" % (k, v) for k, v in list(self._site_state.items())[:6])
            if _st:
                _tip += "（诊断：%s）" % _st
            content = (content + "\n" + _tip) if content else _tip

        vod = {
            "vod_id": raw,
            "vod_name": title or ("TMDB %s" % mid),
            "vod_pic": self._img(info.get("poster_path")) or self._img(info.get("backdrop_path")),
            "vod_bg": self._img(info.get("backdrop_path"), "w1280"),
            "vod_remarks": remark_note,
            "vod_year": str(year) if year else "",
            "vod_area": "/".join(countries[:2]),
            "vod_lang": "/".join(langs[:2]),
            "vod_actor": "、".join(actors),
            "vod_director": "、".join(directors),
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
            "vod_duration": str(runtime) if runtime else "",
        }
        if _no_line:
            vod["vod_play_url"] = ""
        with self._lock:
            self._cache[cache_key] = (time.time(), vod)
        return {"list": [vod]}

    def searchContent(self, key="", quick=False, page="1", pg=None, **kw):
        if pg is not None:
            page = pg
        try:
            pn = max(int(page or 1), 1)
        except Exception:
            pn = 1
        kwd = str(key or "").strip()
        if not kwd:
            return {"list": [], "page": pn, "pagecount": pn, "limit": PAGE_SIZE, "total": 0}
        data = self._tmdb("/search/multi", {"query": kwd, "page": pn, "include_adult": "false"})
        if not data or not isinstance(data, dict):
            return {"list": [self._diag("搜索失败", kwd, self._last_err)], "page": pn,
                    "pagecount": pn, "limit": PAGE_SIZE, "total": 1}
        items = []
        for x in (data.get("results") or []):
            mt = x.get("media_type")
            if mt == "movie":
                items.append(self._card(x, "movie"))
            elif mt == "tv":
                items.append(self._card(x, "tv"))
        items = [x for x in items if x["vod_name"]]
        total = int(data.get("total_results") or 0)
        pages = int(data.get("total_pages") or pn)
        if pages > 500:
            pages = 500
        if not items:
            return {"list": [self._diag("搜索无结果", kwd, "TMDB")], "page": pn,
                    "pagecount": pn, "limit": PAGE_SIZE, "total": 1}
        return {"list": items, "page": pn, "pagecount": pages, "limit": PAGE_SIZE, "total": total}

    def playerContent(self, flag="", pid=None, vipFlags=None, id=None, **kw):
        if pid is None:
            pid = id
        url = str(pid or "").strip()
        if not url or not url.startswith("http"):
            return {"parse": 1, "url": url, "header": self.headers, "jx": 1}
        low = url.lower()
        # ★ 播放页(/play/<id>、/share/<hash>)先解析成 m3u8 直链再交给播放器:
        #   红牛/海豚/速播/西瓜 给的都是网页, 不解析的话壳要自己嗅探, 起播慢且容易黑屏
        if "/play/" in low or "/share/" in low:
            real = self._play_cache.get(url)
            if not real or time.time() - self._play_ts.get(url, 0) > 900:
                real = self._resolve_play(url)
                if real:
                    self._play_cache[url] = real
                    self._play_ts[url] = time.time()
            if real:
                return {"parse": 0, "url": self._clean_url(real),
                        "header": self.playHeaders, "jx": 0, "adblock": 0}
            return {"parse": 1, "url": url, "header": self.playHeaders, "jx": 1}
        if ".m3u8" in low or ".mp4" in low:
            return {"parse": 0, "url": self._clean_url(url), "header": self.playHeaders,
                    "jx": 0, "adblock": 0}

    def _resolve_share(self, url):
        code, raw = self._fetch(url, 12)
        if code != 200 or not raw:
            return ""
        text = raw.decode("utf-8", "ignore")
        m = re.search(r'var\s+main\s*=\s*["\']?([^"\';]{5,200}?\.m3u8[^"\';]*)', text)
        if not m:
            m = re.search(r'["\'](/[^"\']{5,200}?\.m3u8[^"\']*)["\']', text)
        if not m:
            return ""
        p = m.group(1).strip()
        if p.startswith("//"):
            return "https:" + p
        if p.startswith("http"):
            return self._clean_url(p)
        host = urllib.parse.urlsplit(url)
        return self._clean_url("%s://%s%s" % (host.scheme, host.netloc, p if p.startswith("/") else "/" + p))

    def localProxy(self, params):
        return None

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return ".m3u8" in u or ".mp4" in u

    def manualVideoCheck(self):
        return False

    def destroy(self):
        self._cache = {}
        self._scan = {}
        try:
            if getattr(self, "_scan_pool", None) is not None:
                self._scan_pool.shutdown(wait=False)
                self._scan_pool = None
        except Exception:
            pass
        self.opener = None
        return None


if __name__ == "__main__":
    import urllib.request as _u
    sp = Spider()
    sp.init({})
    t0 = time.time()
    hc = sp.homeContent(False)
    print("分类数:", len(hc["class"]), "|", [c["type_name"] for c in hc["class"]][:6])
    hv = sp.homeVideoContent()
    print("首页条数:", len(hv["list"]), "总页:", hv.get("pagecount"))
    for v in hv["list"][:3]:
        print("  -", v["vod_name"], "|", v["vod_remarks"], "|", v["vod_pic"][:70])
    for tid in ("mv_pop", "tv_pop", "mv_g878", "tv_cn"):
        r = sp.categoryContent(tid, 1, None, None)
        n = len(r["list"])
        first = r["list"][0]["vod_name"] if r["list"] else "-"
        print("分类 %-8s 条数=%d 首条=%s" % (tid, n, first))
    print("\n搜索:", end=" ")
    sr = sp.searchContent("流浪地球", False, "1")
    print(len(sr["list"]), [x["vod_name"] for x in sr["list"][:3]])
    pick = [x for x in sr["list"] if x["vod_id"].startswith("m")]
    if not pick:
        pick = [x for x in hv["list"] if x["vod_id"].startswith("m")]
    tid = pick[0]["vod_id"] if pick else "m550"
    t1 = time.time()
    d = sp.detailContent([tid])["list"][0]
    print("\n详情(%s) %.2fs: %s | %s" % (tid, time.time() - t1, d["vod_name"], d["vod_remarks"]))
    print("  海报:", d["vod_pic"][:80])
    print("  演员:", d["vod_actor"][:80])
    print("  导演:", d["vod_director"][:40])
    print("  线路:", d["vod_play_from"])
    eps = str(d["vod_play_url"]).split("$$$")
    for i, g in enumerate(eps[:3]):
        first_ep = g.split("#")[0] if g else ""
        print("   %d -> %s" % (i, first_ep[:90]))
    if eps and eps[0]:
        pu = sp.playerContent("", eps[0].split("$")[-1], [])
        print("  播放 parse=%s" % pu.get("parse"), pu.get("url", "")[:80])
        code, body = sp._fetch(pu.get("url", ""), 12)
        print("  直链探测:", code, body[:20] if isinstance(body, bytes) else body)
    alive = 0
    for g in eps:
        u = g.split("#")[0].split("$")[-1]
        c, b = sp._fetch(u, 8)
        if c == 200 and isinstance(b, bytes) and b[:7] == b"#EXTM3U":
            alive += 1
    hit = [k for k, v in sp._site_state.items() if v == "命中"]
    print("  线路 %d 条，可播 %d 条，命中站 %d 个" % (len(d["vod_play_from"].split("$$$")), alive, len(hit)))
    print("  站点状态:", sp._site_state)
    print("\n总耗时 %.2fs" % (time.time() - t0))
