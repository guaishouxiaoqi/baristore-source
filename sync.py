#!/usr/bin/env python3
"""猫猫的综合源: 把三个上游 IPA 源抓取、去重合并成一个 AltSource JSON。

上游(优先级从高到低):
  1. AltGallery          https://raw.githubusercontent.com/bebound/AltGallery/master/all-apps.json
  2. Kevin's Sideload    https://kb01111.github.io/Sideload-Sources/source.json
  3. SideStore Community https://community-apps.sidestore.io/sidecommunity.json

合并规则:
  - 以 bundleIdentifier 为主键聚合同一个应用;
  - 同一应用的同一版本来自多个上游时只保留一条(按上面优先级);
  - 不同版本全部保留, 按版本号从新到旧排序, app.version / app.downloadURL 取最高版本;
  - name / localizedDescription / iconURL / developerName 等展示字段优先取优先级最高的上游;
  - downloadURL 保持上游原始直链, 不改写为第三方镜像;
  - 每个 app 只保留 AltSource 标准字段, 多余字段(如 appPermissions、featuredApps 等源级字段)不搬运。

容错:
  - 某个上游本次抓取失败时, 沿用上次聚合结果中来自该上游的应用(按 app 的
    `_source` 标记识别; 旧文件没有标记时按 bundleIdentifier 对不上新数据判定),
    保证该上游的应用不会因为一次网络抖动被全部丢掉;
  - 全部上游失败时退出非零且不写空文件。

在 GitHub Actions 的 ubuntu 环境直接 `python3 sync.py` 即可, 无第三方依赖。
"""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "apps.json")

# (标识, 名称, URL) —— 顺序即优先级, 高的在前
UPSTREAMS = [
    ("altgallery", "AltGallery",
     "https://raw.githubusercontent.com/bebound/AltGallery/master/all-apps.json"),
    ("kevin", "Kevin's Sideload Source",
     "https://kb01111.github.io/Sideload-Sources/source.json"),
    ("sidecommunity", "SideStore Community Store",
     "https://community-apps.sidestore.io/sidecommunity.json"),
]

SOURCE_NAME = "猫猫的综合源"
SOURCE_SUBTITLE = "聚合 AltGallery、Kevin 与 SideStore Community 的 IPA 源"
SOURCE_DESCRIPTION = (
    "由 guaishouxiaoqi 的 baristore-source 仓库每日自动同步: 合并 AltGallery、"
    "Kevin's Sideload Source 与 SideStore Community Store 三个上游, 按 bundleIdentifier "
    "去重、版本从新到旧排序。在 BariStore「选项 › 源」添加一次即可浏览全部应用。"
    "本源不托管任何 IPA, 所有下载链接均为上游原始直链。"
)

APP_FIELDS = ("bundleIdentifier", "name", "subtitle", "developerName",
              "localizedDescription", "iconURL", "tintColor", "category",
              "screenshots", "screenshotURLs")
VERSION_FIELDS = ("version", "downloadURL", "size", "date", "localizedDescription",
                  "versionDescription", "minOSVersion", "absoluteVersion")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "baristore-source-sync/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def ver_key(v):
    """把 '1.6.2'、'v2.0-beta' 之类的版本号拆成可比较的键: 数字段按整数、字母段按字符串,
    数字段排在字母段前面; 尾部零截掉, 使 '1.6' 与 '1.6.0' 视为同一版本。"""
    parts = []
    cur = ""
    for ch in str(v).strip().lstrip("vV"):
        if ch.isdigit():
            if cur and not cur.isdigit():
                parts.append((1, cur))
                cur = ch
            else:
                cur += ch
        elif ch.isalpha():
            if cur and cur.isdigit():
                parts.append((0, int(cur)))
                cur = ch
            else:
                cur += ch
        else:
            if cur:
                parts.append((0, int(cur)) if cur.isdigit() else (1, cur))
                cur = ""
    if cur:
        parts.append((0, int(cur)) if cur.isdigit() else (1, cur))
    while parts and parts[-1] == (0, 0):
        parts.pop()
    return parts


def app_versions(app):
    """一个上游 app 的全部版本条目; 上游只给顶层 version/downloadURL 时合成一条。"""
    vs = app.get("versions")
    if isinstance(vs, list) and vs:
        out = []
        for v in vs:
            if isinstance(v, dict) and v.get("version") and v.get("downloadURL"):
                out.append({k: v[k] for k in VERSION_FIELDS if k in v})
        if out:
            return out
    if app.get("version") and app.get("downloadURL"):
        return [{k: app[k] for k in VERSION_FIELDS if k in app}]
    return []


def clean_app(app, versions):
    out = {}
    for k in APP_FIELDS:
        if app.get(k) not in (None, ""):
            out[k] = app[k]
    out["versions"] = versions
    return out


def load_previous():
    """上次的聚合结果(容错用): {bundleIdentifier: app}。没有或损坏时返回 {}。"""
    try:
        with open(OUT, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    prev = {}
    for a in data.get("apps") or []:
        bid = a.get("bundleIdentifier")
        if bid:
            prev[bid] = a
    return prev


def main():
    previous = load_previous()
    by_bid = {}        # bid -> {"meta": 最高优先级上游的展示字段, "meta_src": key, "versions": {ver: (entry, src)}}
    failed = []
    counts = {}

    for key, _name, url in UPSTREAMS:
        try:
            data = fetch(url)
            apps = data.get("apps") if isinstance(data, dict) else None
            if not isinstance(apps, list):
                raise ValueError("上游 JSON 没有 apps 数组")
        except Exception as e:
            failed.append(key)
            print("抓取失败 %s: %s (沿用上次结果中该源的应用)" % (key, e), file=sys.stderr)
            # 沿用上次聚合中来自该源的应用: _source 标记优先, 没有标记时该源独占的
            # bundleIdentifier(本次其它源也没抓到)同样保留。
            for bid, a in previous.items():
                src = a.get("_source") or ""
                mine = src == key
                if not mine and not src and key == UPSTREAMS[0][0]:
                    mine = True  # 旧文件无标记时, 首个源的展示字段即来自它, 先归它
                if mine and bid not in by_bid:
                    by_bid[bid] = {"meta": a, "meta_src": key,
                                   "versions": {v.get("version"): (v, key)
                                                for v in app_versions(a) if v.get("version")}}
            counts[key] = sum(1 for a in previous.values()
                              if (a.get("_source") or "") == key) or len(by_bid)
            continue

        counts[key] = len(apps)
        for app in apps:
            bid = app.get("bundleIdentifier")
            if not bid or not app.get("name"):
                continue
            versions = app_versions(app)
            if not versions:
                continue
            slot = by_bid.setdefault(bid, {"meta": None, "meta_src": None, "versions": {}})
            if slot["meta"] is None:      # 第一次见到: 按优先级顺序即最高优先上游
                slot["meta"] = app
                slot["meta_src"] = key
            for v in versions:
                ver = str(v.get("version"))
                if ver not in slot["versions"]:   # 同版本多源只保留最高优先的一条
                    slot["versions"][ver] = (v, key)

    if len(failed) == len(UPSTREAMS):
        print("全部上游抓取失败, 不写出文件。", file=sys.stderr)
        return 1
    if not by_bid:
        print("合并结果为空, 不写出文件。", file=sys.stderr)
        return 1

    apps_out = []
    for bid, slot in by_bid.items():
        versions = [e for e, _s in sorted(slot["versions"].values(),
                                          key=lambda t: ver_key(t[0].get("version")), reverse=True)]
        if not versions:
            continue
        merged = clean_app(slot["meta"], versions)
        top = versions[0]
        merged["version"] = top.get("version")
        merged["downloadURL"] = top.get("downloadURL")
        if top.get("size") is not None:
            merged["size"] = top["size"]
        # 标记该应用展示字段的来源(也是同版本去重时的胜出源), 供下次某源失败时沿用
        merged["_source"] = slot["meta_src"]
        apps_out.append(merged)

    apps_out.sort(key=lambda a: (str(a.get("name", "")).lower(), a.get("bundleIdentifier", "")))

    total_versions = sum(len(a["versions"]) for a in apps_out)
    doc = {
        "name": SOURCE_NAME,
        "subtitle": SOURCE_SUBTITLE,
        "description": SOURCE_DESCRIPTION,
        "iconURL": "",
        "apps": apps_out,
    }
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, OUT)

    upstream_apps = sum(counts.get(k, 0) for k, _n, _u in UPSTREAMS)
    print("上游应用数: " + ", ".join("%s=%d" % (k, counts.get(k, 0)) for k, _n, _u in UPSTREAMS))
    print("合并后应用数: %d (版本条目共 %d 条), 重复合并掉 %d 个应用条目"
          % (len(apps_out), total_versions, upstream_apps - len(apps_out)))
    if failed:
        print("本次抓取失败的上游: %s (已沿用上次结果)" % ", ".join(failed), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
