# 猫猫的综合源（baristore-source）

把三个上游 IPA 源合并成一个 AltSource JSON，在 BariStore 里只需添加一次即可浏览全部应用。每天自动同步去重，本仓库不托管任何 IPA，所有下载链接均为上游原始直链。

## 添加方法

在 BariStore「选项 › 源」中粘贴下面这个链接添加即可：

```
https://raw.githubusercontent.com/guaishouxiaoqi/baristore-source/main/apps.json
```

## 包含的上游

| 上游 | 链接 | 本次应用数 |
| --- | --- | --- |
| AltGallery | https://raw.githubusercontent.com/bebound/AltGallery/master/all-apps.json | 148 |
| Kevin's Sideload Source | https://kb01111.github.io/Sideload-Sources/source.json | 55 |
| SideStore Community Store | https://community-apps.sidestore.io/sidecommunity.json | 23 |

首次合并统计（2026-12-29）：上游共 226 个应用条目，去重合并后 203 个应用、349 个版本条目，重复合并掉 23 个。

备用：AltGallery 代理版与原版为同一批应用，本源不重复合并；GitHub 直连不稳时可手动添加代理版：https://gh-proxy.com/https://raw.githubusercontent.com/bebound/AltGallery/master/all-apps.json

## 去重规则

- 以 `bundleIdentifier` 为主键聚合同一个应用；
- 同一应用的同一版本来自多个上游时只保留一条，优先级为 AltGallery > Kevin > SideStore Community；
- 不同版本全部保留，按版本号从新到旧排序，应用的默认版本（`version` / `downloadURL`）取最高版本；
- 应用名称、描述、图标、开发者等展示字段优先取优先级最高的上游；
- `downloadURL` 保持上游原始直链，不改写为第三方镜像；
- 每个应用保留 AltSource 标准字段，并带 `_source` 标记注明展示字段来源上游（BariStore 会忽略未知字段）。

## 自动同步

- `sync.py`：依次抓取三个上游、按上述规则合并、写出根目录的 `apps.json`。某个上游临时抓取失败时沿用上次聚合中来自该源的应用，不会把其应用全部丢掉；全部上游失败时不写空文件。无第三方依赖，`python3 sync.py` 即可运行。
- GitHub Actions 工作流 `.github/workflows/sync.yml`：每天凌晨（UTC 03:00，北京时间 11:00）自动运行，也可在 Actions 页面手动触发（workflow_dispatch）；仅当 `apps.json` 有变化时才自动提交推送，权限仅限 `contents: write`。

## 文件

- `apps.json`：聚合结果（AltSource 格式），供 BariStore 添加为源；
- `sync.py`：同步合并脚本；
- `.github/workflows/sync.yml`：定时同步工作流。
