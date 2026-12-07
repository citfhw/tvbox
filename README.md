# tvbox

TVBox / FongMi 影视配置仓库。`api.json` 为入口配置，`py/` 下为 Python 站点源（需支持 Python 源的壳，如 OK影视 / FongMi 系）。
本仓库由本地 `ghsync.py` 增量同步维护。

## 导入

```
https://raw.githubusercontent.com/citfhw/tvbox/refs/heads/main/api.json
```

国内直连 raw 不通时用代理前缀：

```
https://gh-proxy.com/https://raw.githubusercontent.com/citfhw/tvbox/refs/heads/main/api.json
```

配置内全部使用相对路径（`./py/xxx.py`、`./wallpaper.jpg`），以配置文件 URL 为基准解析，因此仓库目录结构必须保持不变。
