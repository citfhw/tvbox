# -*- coding: utf-8 -*-
"""
奶酪┃秒播 — 纯 Python 自包含 Spider

数据源: https://caiji.dyttzyapi.com/api.php/provide/vod/from/dyttm3u8/
备用域: https://dyttzy5.tv/api.php/provide/vod/from/dyttm3u8/
图片域: https://img.dytt-tupian.com/
播放组: dyttm3u8 (直链 m3u8, vip.dytt-cinema.com / vip.dytt-cine.com, parse=0)

来源与纠正（2026-12-06）:
  - fty.json(qist/tvbox@master) 中「🧀奶酪┃秒播」api=csp_T4Guard，spider key=mainJPan。
  - 网页第二证据（2026.12 饭太硬配置截图）显示奶酪线路名 dyttm3u8，
    播放地址 vip.dytt-cinema.com/{date}/{id}_{hash}/index.m3u8，图床 img.dytt-tupian.com。
  - GitHub 第二证据（grep.app，检索日 2026-12-06）：dyttm3u8=电影天堂资源，采集接口
    caiji.dyttzyapi.com/api.php/provide/vod/from/dyttm3u8/；geoisam/FuckScripts@main
    的 categories 表与本次 ac=list 的 33 项分类一致，只作形态参考。
  - 实测该接口有 85470 条数据、33 个分类（ac=list 的 class[]，含 type_pid）；
    detail 的 vod_play_from=dyttm3u8。奶酪与光影(apibfzy.com)不是同一片库，
    上一版“同源复用”已被同 ID 不同片名证伪（id=45245）。

分类结构（2026-12-06 重排）:
  - 主 tab 五个：电影 / 电视剧 / 综艺 / 动漫 / 短剧，另加「更多」收纳接口全部分类。
  - 每个 tab 的「子类」筛选直接映射真实 type_id（全部用 v=''，走各 tab 默认子类）。
  - 短剧在 API 里只有一个真实分类 type_id=36（type_pid=2，vod_class 为空），
    已提升为独立大类；隐藏 id 17/18/19/35 实测均 0 条，未加入。
  - API 父级分类本身几乎空（t=1 为 0 条、t=2 仅 1 条），内容都在 type_pid>0 的子类，
    因此必须把主 tab 映射到一个非空默认子类，不能直接用 1/2/3/4 请求接口。

特性:
  - 只用 Python 标准库：不依赖 base.spider、requests、js2py、execjs 或外部 jar
  - 标准 macCMS provide API，全 JSON，直链 m3u8 parse=0
  - 筛选：子类切真实分类；year/area 客户端过滤；by 客户端排序
"""
import json
import re
import ssl
import time
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

try:
    _SSL_CTX = ssl._create_unverified_context()
except Exception:
    _SSL_CTX = None

HOSTS = [
    "https://dyttzy5.tv",
    "https://caiji.dyttzyapi.com",
]
API_PATH = "/api.php/provide/vod/from/dyttm3u8/"
IMG_HOST = "https://img.dytt-tupian.com"
UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")

# ac=list 实测 33 项（2026-12-06；上一版记 32 项，漏了新出现的 37 动画片）
TYPE_NAMES = {
    1: "电影片", 2: "连续剧", 3: "综艺片", 4: "动漫片",
    6: "动作片", 7: "喜剧片", 8: "爱情片", 9: "科幻片", 10: "恐怖片",
    11: "剧情片", 12: "战争片", 13: "国产剧", 14: "香港剧", 15: "韩国剧",
    16: "欧美剧", 20: "记录片", 21: "台湾剧", 22: "日本剧", 23: "海外剧",
    24: "泰国剧", 25: "大陆综艺", 26: "港台综艺", 27: "日韩综艺", 28: "欧美综艺",
    29: "国产动漫", 30: "日韩动漫", 31: "欧美动漫", 32: "港台动漫", 33: "海外动漫",
    34: "伦理片", 36: "短剧", 37: "动画片",
}

# 主 tab：children 是用户指定的子类顺序，extra 是从 API class[] 多解析出来的同类目
TAB_GROUPS = [
    {'name': '电影', 'tid': 1,
     'children': [6, 7, 8, 9, 10, 12, 37, 20], 'extra': [11, 34]},
    {'name': '电视剧', 'tid': 2,
     'children': [16, 13, 14, 21, 15, 22, 23, 24], 'extra': []},
    {'name': '综艺', 'tid': 3,
     'children': [25, 26, 27], 'extra': [28]},
    {'name': '动漫', 'tid': 4,
     'children': [29, 30, 31, 32], 'extra': [33]},
    {'name': '短剧', 'tid': 36,
     'children': [36], 'extra': []},
]
MORE_TID = 900  # 本地虚拟 tab id，categoryContent 里换成真实 type_id
ALL_TIDS = [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 21,
            22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 36, 37]
# 父级分类空/近空，主 tab 未选子类时落到该组第一个非空子类
DEFAULT_TID = {1: 6, 2: 16, 3: 25, 4: 29, 36: 36, MORE_TID: 36}
YEARS = ['全部'] + [str(y) for y in range(2026, 1999, -1)]
AREAS = ['全部', '大陆', '中国大陆', '中国香港', '中国台湾', '美国', '日本',
         '韩国', '泰国', '英国', '法国', '印度', 'other']
BY_LIST = [('默认', ''), ('按时间', 'time'), ('按评分', 'score'), ('按热度', 'hits')]


def _group(tab_tid):
    for g in TAB_GROUPS:
        if g['tid'] == tab_tid:
            return g
    return None


def _sub_values(tids):
    out = [{'n': '全部', 'v': ''}]
    for tid in tids:
        if tid in TYPE_NAMES:
            out.append({'n': TYPE_NAMES[tid], 'v': str(tid)})
    return out


def _filters_for(tab_tid):
    g = _group(tab_tid)
    tids = (g['children'] + g['extra']) if g else ALL_TIDS
    return [
        {'key': 'sub', 'name': '子类', 'value': _sub_values(tids)},
        {'key': 'year', 'name': '年份',
         'value': [{'n': y, 'v': '' if y == '全部' else y} for y in YEARS]},
        {'key': 'area', 'name': '地区',
         'value': [{'n': a, 'v': '' if a == '全部' else a} for a in AREAS]},
        {'key': 'by', 'name': '排序',
         'value': [{'n': n, 'v': v} for n, v in BY_LIST]},
    ]


def _effective_tid(tab_tid, ext):
    """子类筛选值直接就是真实 type_id；未选时走主 tab 的非空默认子类。"""
    sub = str(ext.get('sub') or '').strip()
    if sub.isdigit() and int(sub) in TYPE_NAMES:
        return int(sub)
    try:
        tab = int(tab_tid)
    except Exception:
        tab = MORE_TID
    if tab in DEFAULT_TID:
        return DEFAULT_TID[tab]
    if tab in TYPE_NAMES:
        return tab
    return DEFAULT_TID[MORE_TID]


def _num(value):
    try:
        return float(value)
    except Exception:
        return 0.0


def _split_flags(value):
    s = value or ''
    parts = s.split('$$$') if '$$$' in s else s.split(',')
    return [p.strip() for p in parts if p.strip()]


def _sort_items(raw, by):
    if by == 'time':
        return sorted(raw, key=lambda v: str(v.get('vod_time') or ''), reverse=True)
    if by == 'score':
        return sorted(raw, key=lambda v: _num(v.get('vod_score')), reverse=True)
    if by == 'hits':
        return sorted(raw, key=lambda v: _num(v.get('vod_hits')), reverse=True)
    return raw


class Spider(object):
    def __init__(self):
        self.init()

    def getName(self):
        return "奶酪"

    def getDependence(self):
        """OK影视/FongMi 的 app.py 在 init 后必定探一次依赖；纯 py 源必须返回空串。"""
        return ""

    def init(self, extend=""):
        self.extend = extend if isinstance(extend, str) else ""
        self.header = {
            "User-Agent": UA,
            "Referer": HOSTS[0] + "/",
            "Accept": "application/json, text/plain, */*",
        }
        self._host_idx = 0
        self._detail_cache = {}
        self._home_cache = None
        self._home_ts = 0

    # ---------- 网络（纯标准库 + 双域 failover） ----------
    def _text(self, url, timeout=12):
        req = Request(url, headers=self.header)
        if _SSL_CTX is not None:
            r = urlopen(req, timeout=timeout, context=_SSL_CTX)
        else:
            r = urlopen(req, timeout=timeout)
        try:
            data = r.read()
        finally:
            try:
                r.close()
            except Exception:
                pass
        return data.decode('utf-8', 'ignore')

    def _api(self, params, timeout=3):
        # 双域并发竞速：原先按序逐个试，首个域慢/半死时要白等满 timeout 才换域
        # （实测首页 3.9s 与 12~13s 抖动都来自这里）。现在同时发两个域，谁先
        # 返回有效 JSON 用谁，并把该域记为下次首选。
        import concurrent.futures as _cf
        qs = '?' + urlencode(params)
        order = [(self._host_idx + step) % len(HOSTS) for step in range(len(HOSTS))]

        def _one(idx):
            try:
                text = self._text(HOSTS[idx] + API_PATH + qs, timeout)
            except Exception:
                return idx, None
            if not text:
                return idx, None
            try:
                data = json.loads(text.strip().lstrip('\ufeff'))
            except Exception:
                return idx, None
            return (idx, data) if data.get('code') == 1 else (idx, None)

        ex = _cf.ThreadPoolExecutor(max_workers=len(order))
        try:
            futs = [ex.submit(_one, i) for i in order]
            for fut in _cf.as_completed(futs):
                idx, data = fut.result()
                if data is not None:
                    self._host_idx = idx
                    self.header['Referer'] = HOSTS[idx] + '/'
                    return data
        finally:
            ex.shutdown(wait=False)
        return None

    # ---------- 卡片 ----------
    def _card(self, v):
        pic = v.get('vod_pic', '') or ''
        if pic and pic.startswith('/'):
            pic = IMG_HOST + pic
        return {
            'vod_id': str(v.get('vod_id', '')),
            'vod_name': v.get('vod_name', '') or '',
            'vod_pic': pic,
            'vod_remarks': v.get('vod_remarks', '') or '',
        }

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        classes = [{'type_id': str(g['tid']), 'type_name': g['name']} for g in TAB_GROUPS]
        classes.append({'type_id': str(MORE_TID), 'type_name': '更多'})
        filters = {}
        if filter:
            for g in TAB_GROUPS:
                filters[str(g['tid'])] = _filters_for(g['tid'])
            filters[str(MORE_TID)] = _filters_for(MORE_TID)
        return {'class': classes, 'filters': filters}

    def homeVideoContent(self):
        now = int(time.time())
        if self._home_cache is not None and now - self._home_ts < 300:
            return {'list': self._home_cache[:60]}
        d = self._api({'ac': 'videolist', 't': str(DEFAULT_TID[1]), 'pg': 1}, timeout=10)
        vods = [self._card(v) for v in ((d or {}).get('list') or [])[:60]]
        self._home_cache = vods
        self._home_ts = now
        return {'list': vods}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            page = int(pg) if str(pg).isdigit() else 1
        except Exception:
            page = 1
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(extend, str) and extend:
            try:
                ext = json.loads(extend)
            except Exception:
                ext = {}

        real_tid = _effective_tid(tid, ext)
        d = self._api({'ac': 'videolist', 't': str(real_tid), 'pg': str(page)}, timeout=12)
        if not d:
            return {'page': page, 'pagecount': 1, 'limit': 20, 'total': 0, 'list': []}

        raw = _sort_items(list(d.get('list') or []), (ext.get('by') or '').strip())
        year = (ext.get('year') or '').strip()
        area = (ext.get('area') or '').strip()
        if year or area:
            out = []
            for v in raw:
                if year and year not in str(v.get('vod_year') or ''):
                    continue
                if area and area.lower() not in str(v.get('vod_area') or '').lower():
                    continue
                out.append(v)
            raw = out

        return {
            'page': page,
            'pagecount': int(d.get('pagecount') or 1),
            'limit': int(d.get('limit') or 20),
            'total': int(d.get('total') or len(raw)),
            'list': [self._card(v) for v in raw],
        }

    # ---------- 详情 ----------
    def detailContent(self, ids):
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) and ids else str(ids)
        if not vid or vid in ('[]', 'None'):
            return {'list': []}

        d = self._detail_cache.get(vid)
        if d is None:
            for _ in range(2):
                d = self._api({'ac': 'detail', 'ids': quote(vid)}, timeout=12)
                if d and d.get('list'):
                    self._detail_cache[vid] = d
                    break
                time.sleep(0.3)
        if not d or not d.get('list'):
            return {'list': []}

        v = d['list'][0]
        pic = v.get('vod_pic', '') or ''
        if pic and pic.startswith('/'):
            pic = IMG_HOST + pic
        flags = _split_flags(v.get('vod_play_from'))
        urls = [u for u in str(v.get('vod_play_url') or '').split('$$$') if u]
        play_list = []
        for i, flag in enumerate(flags):
            play_list.append({
                'parse': 0,
                'playBits': flag,
                'urls': urls[i] if i < len(urls) else (urls[0] if urls else ''),
            })
        return {'list': [{
            'vod_id': vid,
            'vod_name': v.get('vod_name', '') or '',
            'vod_pic': pic,
            'vod_year': str(v.get('vod_year') or ''),
            'vod_area': str(v.get('vod_area') or ''),
            'vod_remarks': v.get('vod_remarks', '') or '',
            'vod_content': re.sub(r'<[^>]+>', '', v.get('vod_content', '') or ''),
            'vod_play_from': '$$$'.join(flags),
            'vod_play_url': '$$$'.join(urls),
            'vod_play_list': play_list,
        }]}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        try:
            page = int(pg) if str(pg).isdigit() else 1
        except Exception:
            page = 1
        d = self._api({'ac': 'search', 'wd': key, 'pg': str(page)}, timeout=12)
        return {'list': [self._card(v) for v in ((d or {}).get('list') or [])]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        url = id or ''
        if url.startswith('/'):
            url = IMG_HOST + url
        host = urlsplit(url).netloc
        ref_host = 'https://' + host if host else HOSTS[self._host_idx]
        return {
            'parse': 0,
            'playUrl': '',
            'url': url,
            'header': {
                'User-Agent': UA,
                'Referer': ref_host + '/',
                'Origin': ref_host,
            },
        }


_SP = None


def _spider():
    global _SP
    if _SP is None:
        _SP = Spider()
    return _SP


def init(s):
    sp = _spider()
    if isinstance(s, dict):
        sp.extend = str(s.get('extend', '') or '')
    elif isinstance(s, str):
        sp.extend = s
    return sp


def homeContent(s, filter=False):
    return _spider().homeContent(filter)


def homeVideoContent(s):
    return _spider().homeVideoContent()


def categoryContent(s, tid, pg, filter=False, extend=None):
    return _spider().categoryContent(tid, pg, filter, extend)


def detailContent(s, ids):
    return _spider().detailContent(ids)


def searchContent(s, key, quick=False, pg="1"):
    return _spider().searchContent(key, quick, pg)


def playerContent(s, flag, id, vipFlags=None):
    return _spider().playerContent(flag, id, vipFlags)
