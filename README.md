# tvbox

TVBox / FongMi 影视配置仓库。`api.json` 为入口配置，`py/` 下为 Python 站点源（需支持 Python 源的壳，如 OK影视 / FongMi 系）；
`csm.json` 为纯 CMS 采集接口配置（精挑 6 家苹果 CMS `type=1` 站点：干净 3 家（纯净/新4K/西瓜）+ 仅源片水印 1 家（非凡）+ 外链正版平台 2 家（建安/忆梦）；2026-12-31 整片 15s 关键帧复检检出片中博彩广告/二维码浮层共 6 家已剔除（含电影天堂）；无蜘蛛、无相对引用，TVBox / FongMi / OK影视 / Marco Movie / 修狗TV / MisaTV / Panda 通用）。
本仓库由本地 `ghsync.py` 增量同步维护。

## 导入（国内网络优先用代理线路）

```
https://gh-proxy.com/https://raw.githubusercontent.com/citfhw/tvbox/refs/heads/main/api.json
```

直连（境外或已开代理时使用）：

```
https://raw.githubusercontent.com/citfhw/tvbox/refs/heads/main/api.json
```

> 实测：国内多数网络直连 `raw.githubusercontent.com` 会超时/返回 400，代理线路稳定 200。
> 备用代理前缀：`https://ghfast.top/<上面的 raw 原链>`。

配置内全部使用相对路径（`./py/xxx.py`、`./wallpaper.jpg`），以配置文件 URL 为基准解析，因此仓库目录结构必须保持不变。
