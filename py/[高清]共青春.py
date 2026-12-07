# -*- coding: utf-8 -*-
import sys
import re
import json
import time
from urllib.parse import urljoin, quote

sys.path.append('..')
try:
    from base.spider import Spider
except ImportError:
    class Spider:
        def fetch(self, url, headers=None, **kw):
            import requests as rq
            kw.pop('timeout', None)
            r = rq.get(url, headers=headers, timeout=15, **kw)
            r.encoding = 'utf-8'
            return r

HOST = "https://gqc.ink"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

CATEGORIES = {
    "dianying": "电影", "lianxuju": "电视剧", "dongman": "动漫",
    "zongyi": "综艺", "duanju": "短剧",
}

# ---- 筛选: /vodshow/{slug}-{地区}--{排序}------{页码}---{年份}.html (共 12 段) ----
#   实测(2026-10-26) 段位: 0=频道 1=地区 2=排序 8=页码 11=年份
#   页码: 第 1 页必须留空(localhost 实测填 1 + 地区会返回 0 条), 第 N 页填 N
AREA_VALS = ["内地", "中国香港", "中国台湾", "美国", "韩国", "日本", "俄罗斯", "泰国",
             "印度", "英国", "法国", "加拿大", "西班牙", "德国", "越南", "瑞典",
             "新加坡", "马来西亚", "其他"]
YEAR_VALS = [str(y) for y in range(2026, 1999, -1)]
# 「按时间」与默认排序返回完全一致 -> 不下发（会变成死项）
SORT_VALS = [("按人气", "hits"), ("按评分", "score")]
_SEG_SLUG, _SEG_AREA, _SEG_BY, _SEG_PAGE, _SEG_YEAR = 0, 1, 2, 8, 11


def _build_filters():
    out = {}
    for slug in CATEGORIES:
        out[slug] = [
            {"key": "area", "name": "地区",
             "value": [{"n": "全部", "v": ""}] + [{"n": a, "v": a} for a in AREA_VALS]},
            {"key": "year", "name": "年份",
             "value": [{"n": "全部", "v": ""}] + [{"n": y, "v": y} for y in YEAR_VALS]},
            {"key": "by", "name": "排序",
             "value": [{"n": "默认", "v": ""}] + [{"n": n, "v": v} for n, v in SORT_VALS]},
        ]
    return out


FILTERS = _build_filters()

try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(Spider):
    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        # ★ 不在 init 里发网络请求(壳会串行初始化全部源, 一条慢的拖垮整个列表);
        #   域名跳转在这里只做静态兜底, 真实可用性交给各请求的自然重试。
        pass

    def _home_html(self):
        """首页 HTML（进程内缓存 120s）

        ★ 首页推荐要同时喂给 homeContent.list 和 homeVideoContent（不同壳取不同字段），
          共用一次请求，避免开屏打两遍首页。
        """
        now = time.time()
        c = getattr(self, '_home_cache', None)
        if c and (now - c[0]) < 120 and c[1]:
            return c[1]
        try:
            r = self.fetch(HOST + '/', headers={"User-Agent": UA}, timeout=30000)
            h = r.text if hasattr(r, 'text') else str(r)
        except Exception:
            h = ''
        self._home_cache = (now, h)
        return h

    def homeContent(self, filter=False):
        r = {"class": [], "list": [], "filters": FILTERS}
        for k, v in CATEGORIES.items():
            r["class"].append({"type_id": k, "type_name": v})
        # ★ 原来 list 恒为空 → 不少壳的首页「推荐」整块空白，只能靠分类 tab 进
        r["list"] = self._items(self._home_html())[:60]
        return r

    def homeVideoContent(self):
        # ★ 原来直接 return {"list": []}，这就是「首页无数据」的直接原因
        return {"list": self._items(self._home_html())[:60]}

    @staticmethod
    def _seg_url(slug, pg, ext):
        """拼 /vodshow/ 12 段 URL; 第 1 页页码段留空(填 1 会被站点判为空结果)"""
        ext = ext if isinstance(ext, dict) else {}
        p = [""] * 12
        p[_SEG_SLUG] = slug
        for key, idx in (("area", _SEG_AREA), ("by", _SEG_BY), ("year", _SEG_YEAR)):
            v = str(ext.get(key) or "").strip()
            if v:
                p[idx] = v
        if int(pg) > 1:
            p[_SEG_PAGE] = str(int(pg))
        return "-".join(p)

    def categoryContent(self, tid, pg=1, filter=False, extend=""):
        pn = 1
        try: pn = max(int(str(pg)), 1)
        except: pass
        cat = str(tid)
        if cat not in CATEGORIES:
            cat = "dianying"
        try:
            if isinstance(extend, str) and extend.strip().startswith("{"):
                try: extend = json.loads(extend)
                except: extend = {}
            url = "%s/vodshow/%s.html" % (HOST, self._seg_url(cat, pn, extend))
            r = self.fetch(url, headers={"User-Agent": UA}, timeout=30)
            html = r.text if hasattr(r, 'text') else str(r)
            items = self._items(html)
            pc = self._pagecount(html)
            if not items and pn > 1:
                return {"page": pn - 1, "pagecount": pn - 1, "limit": 50, "total": 0, "list": []}
            return {"page": pn, "pagecount": pc, "limit": 50, "total": pc * 50, "list": items}
        except:
            return {"page": pn, "pagecount": 1, "limit": 50, "total": 0, "list": []}

    def detailContent(self, ids):
        if isinstance(ids, list):
            vid = ids[0] if ids else ""
        else:
            vid = str(ids) if ids else ""
        m = re.search(r'(\d+)', str(vid))
        vid = m.group(1) if m else ""
        if not vid:
            return {"list": []}
        try:
            r = self.fetch(f"{HOST}/neirong/{vid}.html", headers={"User-Agent": UA}, timeout=30000)
            h = r.text if hasattr(r, 'text') else str(r)
        except:
            return {"list": []}
        d = {"vod_id": vid, "vod_name": "", "vod_pic": "", "vod_year": "",
             "vod_area": "", "vod_class": "", "vod_director": "", "vod_actor": "",
             "vod_content": "", "vod_remarks": "", "vod_play_from": "", "vod_play_url": ""}
        t1 = re.search(r'<h1[^>]*>(.*?)</h1>', h, re.S)
        if t1:
            clean = re.sub(r'<[^>]+>', ' ', t1.group(1)).strip()
            d["vod_name"] = clean.split('\n')[0].strip()
        if not d["vod_name"]:
            t2 = re.search(r'<title>(.*?)</title>', h)
            if t2: d["vod_name"] = t2.group(1).split("-")[0].strip()
        p = re.search(r'data-original="(https?://[^"]+\.(?:jpg|jpeg|png|webp))"', h, re.I)
        if not p:
            p = re.search(r'data-background="(https?://[^"]+\.(?:jpg|jpeg|png|webp))"', h, re.I)
        if not p:
            p = re.search(r'<img[^>]*src="(https?://[^"]+\.(?:jpg|jpeg|png|webp))"', h, re.I)
        if p: d["vod_pic"] = p.group(1)
        desc_m = re.search(r'class="fed-part-esan[^"]*"[\s\S]*?<span[^>]*>简介[：:]?</span>\s*&nbsp;.*?(?:<a[^>]*>[\s\S]*?</a>)\s*([^<]+)', h)
        if not desc_m:
            desc_m = re.search(r'class="fed-part-esan[^"]*"[\s\S]*?<span[^>]*>简介[：:]?</span>\s*&nbsp;\s*([^<]+)', h)
        if desc_m:
            desc = re.sub(r'\s+', ' ', desc_m.group(1)).strip()[:500]
            d["vod_content"] = desc
        for mi in re.finditer(r'class="fed-deta-info[^"]*"[\s\S]*?>(.*?)</li>', h, re.S):
            t = re.sub(r'<[^>]+>', '', mi.group(1)).strip()
            if "导演" in t: d["vod_director"] = t.split("：")[-1].split(":")[-1].strip()
            elif "主演" in t: d["vod_actor"] = t.split("：")[-1].split(":")[-1].strip()
            elif "年份" in t or "上映" in t:
                ym = re.search(r'(\d{4})', t)
                if ym: d["vod_year"] = ym.group(1)
            elif "备注" in t or "更新" in t: d["vod_remarks"] = t
        try:
            pf, pu = [], []
            tops = re.search(r'fed-drop-tops(.*?)fed-drop-btms', h, re.S)
            route_buttons = []
            if tops:
                for bm in re.finditer(r'href="/bofang/\d+-(\d+)-1\.html"[\s\S]*?>(.*?)<span[^>]*>(\d+)<', tops.group(1), re.S):
                    route = bm.group(1)
                    name = re.sub(r'<[^>]+>', '', bm.group(2)).strip()
                    count = int(bm.group(3))
                    if name and count > 0:
                        route_buttons.append((route, name, count))
            vis = re.search(r'fed-play-item fed-drop-item fed-visible(.*?)</ul>\s*</div>', h, re.S)
            default_eps = []
            default_route = None
            if vis:
                for em in re.finditer(r'href="/bofang/\d+-(\d+)-(\d+)\.html"[\s\S]*?>([^<]+)<', vis.group(1)):
                    r2, nid, name = em.group(1), em.group(2), em.group(3).strip()
                    if not default_route:
                        default_route = r2
                    default_eps.append((int(nid), name))
            if not route_buttons:
                items = re.findall(r'href="(/bofang/\d+-\d+-\d+\.html)"[\s\S]*?>([^<]+)<', h)
                routes = {}
                for href, name in items:
                    name = name.strip()
                    if not name or "报错" in name or "剧情" in name or "简介" in name or "立即播放" in name:
                        continue
                    rm = re.search(r'/bofang/\d+-(\d+)-(\d+)\.html', href)
                    if rm:
                        rt, nid = rm.group(1), rm.group(2)
                        if rt not in routes:
                            routes[rt] = []
                        routes[rt].append(f"{name}${urljoin(HOST, href)}")
                for rt in sorted(routes):
                    pf.append(f"源{len(pf)+1}")
                    pu.append("#".join(routes[rt]))
            else:
                for route, name, count in route_buttons:
                    eps_list = []
                    if default_route == route and default_eps:
                        for nid, ename in default_eps:
                            eps_list.append(f"{ename}${urljoin(HOST, f'/bofang/{vid}-{route}-{nid}.html')}")
                    else:
                        if default_eps:
                            for nid, ename in default_eps:
                                if nid <= count:
                                    eps_list.append(f"{ename}${urljoin(HOST, f'/bofang/{vid}-{route}-{nid}.html')}")
                        else:
                            for nid in range(1, count + 1):
                                eps_list.append(f"第{nid}集${urljoin(HOST, f'/bofang/{vid}-{route}-{nid}.html')}")
                    if eps_list:
                        pf.append(name)
                        pu.append("#".join(eps_list))
            if pf:
                d["vod_play_from"] = "$$$".join(pf)
                d["vod_play_url"] = "$$$".join(pu)
        except:
            pass
        if self._seq is not None:
            for _ln, _uu in zip(str(d.get("vod_play_from") or "").split("$$$"),
                              str(d.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._resolve_play, _ln, _chain[0])
        return {"list": [d]}

    def searchContent(self, key, quick=False, pg="1"):
        return {"list": []}

    def playerContent(self, flag, id, vipFlags=None):
        _flag = str(flag or '')
        _rid = str(id or '')
        # 归一化: 部分壳(OK影视/FongMi)会把 "集名$id" 整条传进来, 剥前缀后统一作缓存键
        if '$' in _rid:
            _h, _t = _rid.rsplit('$', 1)
            if _h and len(_h) <= 40 and not any(_c in _h for _c in '/:?&='):
                _rid = _t
        _pk = (_flag, _rid)
        if self._pc is not None:
            _hit = self._pc.get(_pk)
            if _hit is not None:
                if self._seq is not None:
                    self._seq.schedule_next(self._resolve_play, _flag, _rid)
                return _hit
        _res = self._resolve_play(flag, id, vipFlags)
        if self._pc is not None and isinstance(_res, dict) and _res.get('url') \
                and int(_res.get('parse', 0) or 0) == 0:
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._resolve_play, _flag, _rid)
        return _res

    def _resolve_play(self, flag, id, vipFlags=None):
        a, b = str(flag), str(id) if id else ""
        if a.startswith("http") or "/bofang/" in a:
            url = a
        elif b.startswith("http") or "/bofang/" in b:
            url = b
        elif a.startswith("/"):
            url = urljoin(HOST, a)
        elif b.startswith("/"):
            url = urljoin(HOST, b)
        else:
            url = a
        try:
            r = self.fetch(url, headers={"User-Agent": UA}, timeout=30000)
            h = r.text if hasattr(r, 'text') else str(r)
        except:
            return {"url": ""}
        dm = re.search(r'"dmId"\s*:\s*"([^"]+)"', h)
        if dm:
            u = dm.group(1)
            if u.startswith("http"):
                if ".m3u8" in u:
                    return {"url": u}
                return {"url": u}
        m3u8 = re.search(r'(https?://[^\s"\'<>]+\.m3u8)', h)
        if m3u8:
            return {"url": m3u8.group(1)}
        return {"url": ""}

    def localProxy(self, param):
        pass

    def _pagecount(self, html):
        pc = 1
        # 优先用 data-total 属性 (fed模板分页跳转按钮)
        dt = re.findall(r'data-total="(\d+)"', html)
        for t in dt:
            try: pc = max(pc, int(t))
            except: pass
        # /vodshow/ 格式分页: href="/vodshow/dianying--------2---.html"
        # ★ 页码段后面恒跟 "---" 才 .html; 年份筛选时 URL 以 "-2026.html" 结尾,
        #   原来宽泛的 [^"]*-(\d+)-*--* 会把年份当页码(pagecount 曾算成 2026)
        pages_vod = re.findall(r'/vodshow/[^"]*?-(\d+)-{3}\.html', html)
        for p in pages_vod:
            try:
                n = int(p)
                if n > 1 and n < 10000:
                    pc = max(pc, n)
            except: pass
        # /fenlei/ 格式分页 (兼容旧格式)
        pages_fen = re.findall(r'href="/fenlei/[^"]*-?(\d+)\.html"', html)
        for p in pages_fen:
            try:
                n = int(p)
                if n > 1 and n < 10000:
                    pc = max(pc, n)
            except: pass
        return pc

    def _items(self, html):
        items, seen = [], set()
        # 只取 data-original 的列表项，不取 data-background 的轮播项
        # 轮播项标题和封面不在同一个结构里，混入会导致错位
        cover_map = {}
        # ★ 兼容协议相对地址：站点「明星」区块的图是 //imgwx4.2345.com/...，
        #   原正则只认 https?:// 会漏掉（表现为部分卡片无海报）
        for m in re.finditer(r'data-original="((?:https?:)?//[^"]+)"', html, re.I):
            # 找到 data-original 前面最近的 href (取最后一个，不是第一个)
            before = html[max(0, m.start()-500):m.start()]
            hms = re.findall(r'href="(/neirong/(\d+)\.html)"', before)
            if hms:
                hm = hms[-1]
                vid = hm[1]
                if vid not in cover_map:
                    cover_map[vid] = (hm[0], m.group(1))
        # 标题: fed-list-title
        titles = {}
        for tm in re.finditer(r'class="[^"]*fed-list-title[^"]*"[\s\S]*?href="/neirong/(\d+)\.html"[\s\S]*?>\s*(.*?)\s*</a>', html, re.S):
            name = re.sub(r'<[^>]+>', '', tm.group(2)).strip()
            if name:
                titles[tm.group(1)] = name[:50]
        # 兜底: 排行大卡片没有 fed-list-title，标题在
        #   <a href="/neirong/ID.html"><span class="fed-part-nums ...">1</span>片名<span ...>热度</span></a>
        for tm in re.finditer(r'href="/neirong/(\d+)\.html">\s*'
                              r'(?:<span class="[^"]*fed-part-nums[^"]*"[^>]*>[^<]*</span>)?\s*'
                              r'([^<]{1,80})<', html):
            vid = tm.group(1)
            if vid not in titles:
                nm = tm.group(2).strip()
                if nm:
                    titles[vid] = nm[:50]
        # 合并: 只用列表项的封面
        for vid, (href, pic) in cover_map.items():
            if vid in seen:
                continue
            seen.add(vid)
            if pic.startswith('//'):
                pic = 'https:' + pic
            elif not pic.startswith('http'):
                pic = urljoin(HOST, pic)
            items.append({
                "vod_id": vid, "vod_name": titles.get(vid, ""),
                "vod_pic": pic, "vod_remarks": "", "vod_url": urljoin(HOST, href),
            })
        return items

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
