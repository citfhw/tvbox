#coding=utf-8
#!/usr/bin/python
import sys
import json
import re
import urllib.parse
from datetime import date
sys.path.append('..')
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

# 全局常量 与JS文件完全对齐
DOUBAN_API = "https://frodo.douban.com/api/v2"
API_KEY = "0ac44ae016490db2204ce0a042db2916"
USER_AGENT = "Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/53.0.2785.143 Safari/537.36 MicroMessenger/7.0.9.501 NetType/WIFI MiniProgramEnv/Windows WindowsWechat"
REFERER = "https://servicewechat.com/wx2f9b06c1de1ccfca/84/page-frame.html"
# 图片防盗链后缀
PIC_SUFFIX = '@Referer=https://api.douban.com/@User-Agent=Mozilla/5.0%20(Windows%20NT%2010.0;%20Win64;%20x64)%20AppleWebKit/537.36%20(KHTML,%20like%20Gecko)%20Chrome/113.0.0.0%20Safari/537.36'
# 今日日期，用于判断是否上映
TODAY = date.today().isoformat()

class Spider(Spider):
    def getName(self):
        return "豆瓣"

    def init(self, extend=""):
        print("============{0}============".format(extend))
        pass

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    # 核心：判断影片是否已上映（对齐JS isReleased）
    def isReleased(self, item):
        if item.get("release_date"):
            return item["release_date"] <= TODAY
        if item.get("date"):
            return item["date"] <= TODAY
        return True

    # 核心：构建标准vod结构 对齐JS buildVod
    def buildVod(self, item):
        # 1. 解析类型 movie/剧集 tv/剧集
        rawType = (item.get("type") or "").strip().lower()
        typeName = ""
        if "movie" in rawType:
            typeName = "电影"
        elif "tv" in rawType:
            typeName = "剧集"

        # 2. 解析年份+地区 card_subtitle格式 2025 / 中国大陆
        card_subtitle = item.get("card_subtitle", "")
        year = ""
        region = ""
        import re
        match = re.match(r"^(\d{4})\s*\/\s*([^\/]+)", card_subtitle)
        if match:
            year = match.group(1)
            region = match.group(2).strip()

        # 3. 评分处理
        rating_val = "暂无"
        rating = item.get("rating")
        if rating and rating.get("value", 0) != 0:
            rating_val = str(rating["value"])

        # 4. 图片处理
        pic_url = ""
        pic = item.get("pic", {})
        if pic and pic.get("normal"):
            pic_url = pic["normal"] + PIC_SUFFIX

        return {
            "vod_id": str(item.get("id", "")),
            "vod_name": item.get("title", ""),
            "vod_pic": pic_url,
            "vod_remarks": f"{typeName}评分 {rating_val}",
            "vod_year": f"{year}{region}" if year else ""
        }

    def homeContent(self, filter):
        result = {}
        cateManual = {
            "热播剧集": "tv_hot",
            "热门电影": "hot_movie",
            "热播综艺": "show_hot",
            "电影筛选": "movie",
            "电视筛选": "tv",
            "电影榜单": "rank_list_movie",
            "电视榜单": "rank_list_tv"
        }
        classes = []
        for k in cateManual:
            classes.append({
                'type_name': k,
                'type_id': cateManual[k]
            })
        result['class'] = classes
        if filter:
            result['filters'] = self.config['filter']
        return result

    # 首页推荐列表（对齐JS homeVod）
    def homeVideoContent(self):
        try:
            params = {
                "apikey": API_KEY,
                "has_schedule": True,
                "count": 30
            }
            query = urllib.parse.urlencode(params)
            url = f"{DOUBAN_API}/subject_collection/subject_real_time_hotest/items?{query}"
            rsp = self.fetch(url, headers=self.header, timeout=15)
            jo = json.loads(rsp.text)
            joList = jo.get("subject_collection_items", [])
            lists = []
            for item in joList:
                item_type = item.get("type", "")
                if item_type not in ["movie", "tv"]:
                    continue
                # 过滤未上映
                if not self.isReleased(item):
                    continue
                vod = self.buildVod(item)
                if vod["vod_pic"]:
                    lists.append(vod)
            return {"list": lists}
        except Exception as e:
            return {"list": []}

    # 分类列表（对齐JS category）
    def categoryContent(self, tid, pg, filter, extend):
        result = {
            "list": [],
            "page": int(pg),
            "pagecount": 9999,
            "limit": 30,
            "total": 999999
        }
        try:
            start = (int(pg) - 1) * 30
            path = ""
            req_params = {
                "apikey": API_KEY,
                "has_schedule": True,
                "start": start,
                "count": 30
            }
            # 分支逻辑完全对齐JS
            if tid == "hot_movie":
                path = "/movie/hot_gaia"
                req_params["sort"] = extend.get("sort", "recommend")
                req_params["area"] = extend.get("area", "全部")
                data_key = "items"
            elif tid in ["tv_hot", "show_hot"]:
                sub_type = extend.get("type", tid)
                path = f"/subject_collection/{sub_type}/items"
                data_key = "subject_collection_items"
            elif tid == "movie":
                tags = []
                if extend.get("类型"):
                    tags.append(extend["类型"])
                if extend.get("地区"):
                    tags.append(extend["地区"])
                if extend.get("年代"):
                    tags.append(extend["年代"])
                req_params["tags"] = ",".join([t for t in tags if t.strip()])
                req_params["sort"] = extend.get("sort", "T")
                path = "/movie/recommend"
                data_key = "items"
            elif tid == "tv":
                tags = []
                if extend.get("类型"):
                    tags.append(extend["类型"])
                if extend.get("电视剧形式"):
                    tags.append(extend["电视剧形式"])
                if extend.get("综艺形式"):
                    tags.append(extend["综艺形式"])
                if extend.get("地区"):
                    tags.append(extend["地区"])
                if extend.get("年代"):
                    tags.append(extend["年代"])
                if extend.get("平台"):
                    tags.append(extend["平台"])
                req_params["tags"] = ",".join([t for t in tags if t.strip()])
                req_params["sort"] = extend.get("sort", "T")
                path = "/tv/recommend"
                data_key = "items"
            elif tid in ["rank_list_movie", "rank_list_tv"]:
                # 默认榜单ID对齐JS
                default_rank = {
                    "rank_list_movie": "movie_real_time_hotest",
                    "rank_list_tv": "tv_real_time_hotest"
                }[tid]
                rank_id = extend.get("榜单", default_rank)
                path = f"/subject_collection/{rank_id}/items"
                data_key = "subject_collection_items"
            else:
                return result

            # 拼接请求URL
            query_str = urllib.parse.urlencode(req_params)
            url = f"{DOUBAN_API}{path}?{query_str}"
            rsp = self.fetch(url, headers=self.header, timeout=15)
            jo = json.loads(rsp.text)
            jolist = jo.get(data_key, [])

            videos = []
            for vod_item in jolist:
                if not self.isReleased(vod_item):
                    continue
                vod = self.buildVod(vod_item)
                if vod["vod_pic"]:
                    videos.append(vod)
            result["list"] = videos
            return result
        except Exception as e:
            return result

    # 详情（JS 原版是空实现 -> 点进去一片空白）
    # 说明：豆瓣是影讯库而非视频站，接口只给影视信息、不给播放地址，
    #       所以这里只补全详情字段（简介/演职员/类型/地区/年份/评分/集数），
    #       播放线路保持为空；要看片请用 TVBox 的"全网搜索"跳到其它源。
    def detailContent(self, array):
        result = {"list": []}
        try:
            ids = array if isinstance(array, (list, tuple)) else [array]
            for sid in ids:
                sid = str(sid or "").strip()
                if not sid:
                    continue
                vod = self._detailVod(sid)
                if vod:
                    result["list"].append(vod)
        except Exception as e:
            print("[豆瓣] 详情失败: %s" % e)
        return result

    def _detailRaw(self, sid):
        """取 subject 详情。/movie/{id} 对电影和剧集都有效，失败再试 /tv/{id}"""
        q = urllib.parse.urlencode({"apikey": API_KEY})
        last = None
        for path in ("/movie/%s" % sid, "/tv/%s" % sid):
            try:
                rsp = self.fetch("%s%s?%s" % (DOUBAN_API, path, q),
                                 headers=self.header, timeout=15)
                text = rsp.text if hasattr(rsp, "text") else str(rsp)
                if not text or len(text) < 50:
                    continue
                jo = json.loads(text)
                if jo.get("title"):
                    return jo
            except Exception as e:
                last = e
        if last:
            raise last
        return {}

    @staticmethod
    def _names(lst):
        """[{'name':xx}] -> 'a,b,c'"""
        out = []
        for x in (lst or []):
            if isinstance(x, dict):
                n = x.get("name")
            else:
                n = x
            if n:
                out.append(str(n).strip())
        return ",".join(out)

    def _detailVod(self, sid):
        item = self._detailRaw(sid)
        if not item:
            return None

        pic = item.get("pic") or {}
        pic_url = pic.get("large") or pic.get("normal") or ""
        if pic_url:
            pic_url = pic_url + PIC_SUFFIX

        rating = item.get("rating") or {}
        rating_val = str(rating.get("value")) if rating.get("value") else "暂无"

        raw_type = (item.get("subtype") or item.get("type") or "").strip().lower()
        type_name = "电影" if "movie" in raw_type else ("剧集" if "tv" in raw_type else "")
        # 豆瓣接口把综艺也归为 tv(subtype 同样是 tv)，只能靠类型标签修正
        if type_name == "剧集":
            gl = item.get("genres") or []
            if any(g in ("真人秀", "脱口秀", "综艺", "歌舞") for g in gl):
                type_name = "综艺"

        # 备注：类型 + 集数 + 评分
        parts = []
        if type_name:
            parts.append(type_name)
        ep = item.get("episodes_count")
        if ep:
            parts.append("共%s集" % ep)
        if rating_val != "暂无":
            parts.append("评分%s" % rating_val)

        # 简介正文：简介 + 片长/上映/语言/又名
        lines = []
        intro = (item.get("intro") or "").strip()
        if intro:
            lines.append(intro)
        meta = []
        if item.get("durations"):
            meta.append("片长：" + "/".join(item["durations"]))
        if item.get("pubdate"):
            meta.append("上映：" + "/".join(item["pubdate"]))
        if item.get("aka"):
            meta.append("又名：" + " / ".join(item["aka"]))
        if meta:
            lines.append("　".join(meta))

        return {
            "vod_id": sid,
            "vod_name": item.get("title") or "",
            "vod_pic": pic_url,
            "vod_remarks": " ".join(parts),
            "vod_year": item.get("year") or "",
            "vod_area": ",".join(item.get("countries") or []),
            "vod_lang": ",".join(item.get("languages") or []),
            "vod_actor": self._names(item.get("actors")),
            "vod_director": self._names(item.get("directors")),
            "vod_writer": self._names(item.get("writers")),
            "vod_content": "\n".join(lines),
            "type_name": ",".join(item.get("genres") or []),
            "vod_play_from": "",
            "vod_play_url": "",
        }

    # 搜索（JS 原版同样是空实现）
    # 返回的是包装层 {layout,target,target_type,...}，
    # 只有 layout=='subject' 才是影视条目（其余是 doulist_cards 片单等，必须跳过）。
    # ★ 端点选型：/search/movie 的 total 准确、翻页收敛正确，以它为主；
    #   /search/weixin 结果更全（还能搜到片单/影人）但更容易被拦 -> 主端点报错时回退它。
    # ★ 已知限制：两个端点都会在被高频请求后返回 {"code":103,"msg":"need_login"}
    #   （HTTP 403）。这是 IP 级临时封禁，正常低频使用不受影响，代码里已按"端点报错"
    #   处理并自动换端点；若两端点同时被封，搜索会暂时为空，隔一段时间自行恢复。
    SEARCH_PATHS = ("/search/movie", "/search/weixin")

    def searchContent(self, key, quick, pg=1):
        result = {"list": [], "page": int(pg or 1), "pagecount": 1,
                  "limit": 20, "total": 0}
        try:
            pg = int(pg or 1)
            start = (pg - 1) * 20
            q = urllib.parse.urlencode({
                "apikey": API_KEY, "q": key, "count": 20, "start": start
            })
            for path in self.SEARCH_PATHS:
                try:
                    rsp = self.fetch("%s%s?%s" % (DOUBAN_API, path, q),
                                     headers=self.header, timeout=15)
                    text = rsp.text if hasattr(rsp, "text") else str(rsp)
                    if not text or len(text) < 50:
                        continue
                    jo = json.loads(text)
                    # 错误响应（如 weixin 抽风返 code=103 need_login）-> 换下一个端点；
                    # 但"正常响应且确实 0 条"不能回退，否则第 2 页会翻出另一套结果。
                    if jo.get("code") and not jo.get("items"):
                        print("[豆瓣] 搜索 %s 返回错误 code=%s msg=%s"
                              % (path, jo.get("code"), jo.get("msg")))
                        continue
                except Exception as e:
                    print("[豆瓣] 搜索 %s 失败: %s" % (path, e))
                    continue

                vods = []
                for it in (jo.get("items") or []):
                    if not isinstance(it, dict) or it.get("layout") != "subject":
                        continue
                    vod = self._searchVod(it)
                    if vod and vod.get("vod_pic"):
                        vods.append(vod)

                result["list"] = vods
                # 翻页收敛：本页不足一页 = 已是最后一页
                total = jo.get("total")
                if len(vods) < 20:
                    result["pagecount"] = pg
                elif isinstance(total, int) and total > 0:
                    result["pagecount"] = (total + 19) // 20
                    result["total"] = total
                else:
                    result["pagecount"] = pg + 1
                break
        except Exception as e:
            print("[豆瓣] 搜索失败: %s" % e)
        return result

    @staticmethod
    def _poster(cover_url):
        """搜索结果只有横幅裁剪图 cover_url，从中抽 photo id 拼标准海报。
        直接改裁剪参数会拿到 435KB 原图；去掉 query 只返回 12 字节错误占位图。"""
        if not cover_url:
            return ""
        m = re.search(r"/public/(p\d+)\.(?:jpg|png|webp)", cover_url)
        if m:
            return "https://img3.doubanio.com/view/photo/s_ratio_poster/public/%s.jpg" % m.group(1)
        return cover_url

    def _searchVod(self, it):
        """把搜索结果包装层归一化成 buildVod 能吃的结构"""
        t = it.get("target") or {}
        sid = str(t.get("id") or it.get("target_id") or "").strip()
        if not sid:
            return None

        # 类型：包装层的 target_type 最准，没有再从 uri 兜底
        ttype = (it.get("target_type") or "").strip().lower()
        if not ttype:
            uri = t.get("uri") or ""
            ttype = "movie" if "/movie/" in uri else ("tv" if "/tv/" in uri else "")

        # card_subtitle 在搜索结果里没有年份，补上让 buildVod 能解析出年份+地区
        cs = t.get("card_subtitle") or ""
        year = t.get("year") or ""
        if year and not cs.startswith(year):
            cs = ("%s / %s" % (year, cs)) if cs else year

        return self.buildVod({
            "id": sid,
            "title": t.get("title") or "",
            "type": ttype,
            "card_subtitle": cs,
            "rating": t.get("rating") or {},
            "pic": {"normal": self._poster(t.get("cover_url"))},
        })

    def playerContent(self, flag, id, vipFlags):
        return {}

    # 请求头 和JS完全一致
    # ★ 2026-12-31 兼容 MarcoMovie：宿主 HTTP 桥把 Host / Connection 视为
    #   「自定义传输层/分帧头」而直接拒绝（UnsupportedFeature），导致所有豆瓣请求失败、
    #   homeVideoContent 被 except 吞成空列表。Host 由 HTTP 客户端自动生成，无需手写；
    #   Connection 也由连接池管理，去掉后与浏览器结果一致。
    header = {
        "Referer": REFERER,
        "User-Agent": USER_AGENT
    }

    def localProxy(self, param):
        return [200, "video/MP2T", b"", ""]

    # 筛选配置 完全复制JS filters
    config = {
        "player": {},
        "filter": {
            "hot_movie": [
                {"key": "sort", "name": "排序", "value": [
                    {"n": "热度", "v": "recommend"},
                    {"n": "最新", "v": "time"},
                    {"n": "评分", "v": "rank"}
                ]},
                {"key": "area", "name": "地区", "value": [
                    {"n": "全部", "v": "全部"},
                    {"n": "华语", "v": "华语"},
                    {"n": "欧美", "v": "欧美"},
                    {"n": "韩国", "v": "韩国"},
                    {"n": "日本", "v": "日本"}
                ]}
            ],
            "tv_hot": [
                {"key": "type", "name": "分类", "value": [
                    {"n": "综合", "v": "tv_hot"},
                    {"n": "国产剧", "v": "tv_domestic"},
                    {"n": "欧美剧", "v": "tv_american"},
                    {"n": "日剧", "v": "tv_japanese"},
                    {"n": "韩剧", "v": "tv_korean"},
                    {"n": "动画", "v": "tv_animation"}
                ]}
            ],
            "show_hot": [
                {"key": "type", "name": "分类", "value": [
                    {"n": "综合", "v": "show_hot"},
                    {"n": "国内", "v": "show_domestic"},
                    {"n": "国外", "v": "show_foreign"}
                ]}
            ],
            "movie": [
                {"key": "类型", "name": "类型", "value": [
                    {"n": "全部类型", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "动作", "v": "动作"}, {"n": "科幻", "v": "科幻"}, {"n": "动画", "v": "动画"}, {"n": "悬疑", "v": "悬疑"}, {"n": "犯罪", "v": "犯罪"}, {"n": "惊悚", "v": "惊悚"}, {"n": "冒险", "v": "冒险"}, {"n": "音乐", "v": "音乐"}, {"n": "历史", "v": "历史"}, {"n": "奇幻", "v": "奇幻"}, {"n": "恐怖", "v": "恐怖"}, {"n": "战争", "v": "战争"}, {"n": "传记", "v": "传记"}, {"n": "歌舞", "v": "歌舞"}, {"n": "武侠", "v": "武侠"}, {"n": "情色", "v": "情色"}, {"n": "灾难", "v": "灾难"}, {"n": "西部", "v": "西部"}, {"n": "纪录片", "v": "纪录片"}, {"n": "短片", "v": "短片"}
                ]},
                {"key": "地区", "name": "地区", "value": [
                    {"n": "全部地区", "v": ""}, {"n": "华语", "v": "华语"}, {"n": "欧美", "v": "欧美"}, {"n": "韩国", "v": "韩国"}, {"n": "日本", "v": "日本"}, {"n": "中国大陆", "v": "中国大陆"}, {"n": "美国", "v": "美国"}, {"n": "中国香港", "v": "中国香港"}, {"n": "中国台湾", "v": "中国台湾"}, {"n": "英国", "v": "英国"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "意大利", "v": "意大利"}, {"n": "西班牙", "v": "西班牙"}, {"n": "印度", "v": "印度"}, {"n": "泰国", "v": "泰国"}, {"n": "俄罗斯", "v": "俄罗斯"}, {"n": "加拿大", "v": "加拿大"}, {"n": "澳大利亚", "v": "澳大利亚"}, {"n": "爱尔兰", "v": "爱尔兰"}, {"n": "瑞典", "v": "瑞典"}, {"n": "巴西", "v": "巴西"}, {"n": "丹麦", "v": "丹麦"}
                ]},
                {"key": "sort", "name": "排序", "value": [
                    {"n": "近期热度", "v": "T"}, {"n": "首映时间", "v": "R"}, {"n": "高分优先", "v": "S"}
                ]},
                {"key": "年代", "name": "年代", "value": [
                    {"n": "全部年代", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2010年代", "v": "2010年代"}, {"n": "2000年代", "v": "2000年代"}, {"n": "90年代", "v": "90年代"}, {"n": "80年代", "v": "80年代"}, {"n": "70年代", "v": "70年代"}, {"n": "60年代", "v": "60年代"}, {"n": "更早", "v": "更早"}
                ]}
            ],
            "tv": [
                {"key": "类型", "name": "类型", "value": [
                    {"n": "不限", "v": ""}, {"n": "电视剧", "v": "电视剧"}, {"n": "综艺", "v": "综艺"}
                ]},
                {"key": "电视剧形式", "name": "电视剧形式", "value": [
                    {"n": "不限", "v": ""}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"}, {"n": "悬疑", "v": "悬疑"}, {"n": "动画", "v": "动画"}, {"n": "武侠", "v": "武侠"}, {"n": "古装", "v": "古装"}, {"n": "家庭", "v": "家庭"}, {"n": "犯罪", "v": "犯罪"}, {"n": "科幻", "v": "科幻"}, {"n": "恐怖", "v": "恐怖"}, {"n": "历史", "v": "历史"}, {"n": "战争", "v": "战争"}, {"n": "动作", "v": "动作"}, {"n": "冒险", "v": "冒险"}, {"n": "传记", "v": "传记"}, {"n": "剧情", "v": "剧情"}, {"n": "奇幻", "v": "奇幻"}, {"n": "惊悚", "v": "惊悚"}, {"n": "灾难", "v": "灾难"}, {"n": "歌舞", "v": "歌舞"}, {"n": "音乐", "v": "音乐"}
                ]},
                {"key": "综艺形式", "name": "综艺形式", "value": [
                    {"n": "不限", "v": ""}, {"n": "真人秀", "v": "真人秀"}, {"n": "脱口秀", "v": "脱口秀"}, {"n": "音乐", "v": "音乐"}, {"n": "歌舞", "v": "歌舞"}
                ]},
                {"key": "地区", "name": "地区", "value": [
                    {"n": "全部地区", "v": ""}, {"n": "华语", "v": "华语"}, {"n": "欧美", "v": "欧美"}, {"n": "国外", "v": "国外"}, {"n": "韩国", "v": "韩国"}, {"n": "日本", "v": "日本"}, {"n": "中国大陆", "v": "中国大陆"}, {"n": "中国香港", "v": "中国香港"}, {"n": "美国", "v": "美国"}, {"n": "英国", "v": "英国"}, {"n": "泰国", "v": "泰国"}, {"n": "中国台湾", "v": "中国台湾"}, {"n": "意大利", "v": "意大利"}, {"n": "法国", "v": "法国"}, {"n": "德国", "v": "德国"}, {"n": "西班牙", "v": "西班牙"}, {"n": "俄罗斯", "v": "俄罗斯"}, {"n": "瑞典", "v": "瑞典"}, {"n": "巴西", "v": "巴西"}, {"n": "丹麦", "v": "丹麦"}, {"n": "印度", "v": "印度"}, {"n": "加拿大", "v": "加拿大"}, {"n": "爱尔兰", "v": "爱尔兰"}, {"n": "澳大利亚", "v": "Australia"}
                ]},
                {"key": "sort", "name": "排序", "value": [
                    {"n": "近期热度", "v": "T"}, {"n": "首播时间", "v": "R"}, {"n": "高分优先", "v": "S"}
                ]},
                {"key": "年代", "name": "年代", "value": [
                    {"n": "全部", "v": ""}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"}, {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"}, {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2010年代", "v": "2010年代"}, {"n": "2000年代", "v": "2000年代"}, {"n": "90年代", "v": "90年代"}, {"n": "80年代", "v": "80年代"}, {"n": "70年代", "v": "70年代"}, {"n": "60年代", "v": "60年代"}, {"n": "更早", "v": "更早"}
                ]},
                {"key": "平台", "name": "平台", "value": [
                    {"n": "全部", "v": ""}, {"n": "腾讯视频", "v": "腾讯视频"}, {"n": "爱奇艺", "v": "爱奇艺"}, {"n": "优酷", "v": "优酷"}, {"n": "湖南卫视", "v": "湖南卫视"}, {"n": "Netflix", "v": "Netflix"}, {"n": "HBO", "v": "HBO"}, {"n": "BBC", "v": "BBC"}, {"n": "NHK", "v": "NHK"}, {"n": "CBS", "v": "CBS"}, {"n": "NBC", "v": "NBC"}, {"n": "tvN", "v": "tvN"}
                ]}
            ],
            "rank_list_movie": [
                {"key": "榜单", "name": "榜单", "value": [
                    {"n": "实时热门电影", "v": "movie_real_time_hotest"},
                    {"n": "一周口碑电影榜", "v": "movie_weekly_best"},
                    {"n": "豆瓣电影Top250", "v": "movie_top250"}
                ]}
            ],
            "rank_list_tv": [
                {"key": "榜单", "name": "榜单", "value": [
                    {"n": "实时热门电视", "v": "tv_real_time_hotest"},
                    {"n": "华语口碑剧集榜", "v": "tv_chinese_best_weekly"},
                    {"n": "全球口碑剧集榜", "v": "tv_global_best_weekly"},
                    {"n": "国内口碑综艺榜", "v": "show_chinese_best_weekly"},
                    {"n": "国外口碑综艺榜", "v": "show_global_best_weekly"}
                ]}
            ]
        }
    }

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

import json as _lq_json
import os as _lq_os
import tempfile as _lq_tempfile
import threading as _lq_threading

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路，实测「爱奇艺」
# 线路 playerContent 单独 2.72s，把详情从原始接口 0.43s 拖到 3.22s（总时限 3.5s）。
# 现改为：① 按「磁盘持久化的实测画质缓存 + 静态线路信誉档位」立即排序，详情零等待；
# ② 只把未缓存的前 3 条高价值候选交给 daemon 线程后台探测，结果写磁盘缓存
#    （tempdir/xpg_lq_cache.json，按线路名，TTL 7 天），后续任何剧集直接命中。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_ef2984fb.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = _lq_threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
# 静态信誉档位（2026-12-26 多条详情实测：zijian/fym 真高码率，Ksvideo/bytedance 常假 4K）
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = __import__("time").time()
            if _lq_os.path.exists(_LQ_DISK_CACHE):
                d = _lq_json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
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
                _lq_json.dump({'items': _LQ_DISK}, f)
            _lq_os.replace(tmp, _LQ_DISK_CACHE)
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
    """越小越靠前：实测缓存 > 静态信誉档位 > 名称原始档位（与 _lq_key 同 5 元组口径）"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    tier = _lq_static_tier(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    return (0, ti, 1, 0.0, -_lq_name_tier(name, True) / 3840.0)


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
        todo.sort(key=lambda x: (-_lq_static_tier(x[1]), x[0]))
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = __import__("time").time() + _LQ_BG_DL
            for _i, name, play in todo:
                if __import__("time").time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': __import__("time").time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        _lq_threading.Thread(target=work, daemon=True).start()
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

# 2026-11-17: 主方法返回值安全网（防止纯字符串触发 Gson JsonSyntaxException）
try:
    import _safe_api
    _safe_api.install(Spider)
except Exception:
    pass
