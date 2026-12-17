#!/usr/bin/env python3
"""把作者仓库的一个 GitHub Release 同步成 OlivOSPluginHub 的市场登记 PR。

模板工作流会调用本脚本。脚本只依赖 Python 标准库；需要 GH_TOKEN 具备：
- 读取作者仓库 Release / manifest；
- 在作者账号下 fork `OlivOS-Team/OlivOSPluginHub`（若不存在）；
- 向 fork 推分支并向上游打开/更新 PR。
`auto_release` 已开启的条目不需要 PR，脚本会转成一次 repository_dispatch。
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

MARKET_REPO = "OlivOS-Team/OlivOSPluginHub"
API_BASE = "https://api.github.com"
MAX_OPK_BYTES = 100 * 1024 * 1024
USER_AGENT = "olivos-market-sync-template"


class SyncError(Exception):
    pass


class Api:
    def __init__(self, token: str | None = None, base: str = API_BASE) -> None:
        self.token = token or ""
        self.base = base.rstrip("/")

    def request(self, method: str, path_or_url: str, payload: dict | None = None,
                accept: str = "application/vnd.github+json", raw: bool = False,
                allow_404: bool = False, timeout: int = 60):
        url = path_or_url if path_or_url.startswith("http") else self.base + path_or_url
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": accept, "User-Agent": USER_AGENT,
                   "X-GitHub-Api-Version": "2022-11-28"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", "replace")
            if allow_404 and exc.code == 404:
                return None
            raise SyncError(f"{method} {url} -> HTTP {exc.code}: {detail[:500]}") from exc
        except urllib.error.URLError as exc:
            raise SyncError(f"{method} {url} -> {exc.reason}") from exc
        if raw:
            return data
        if not data:
            return None
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError as exc:
            raise SyncError(f"{method} {url} 返回非 JSON: {data[:200]!r}") from exc

    def get_or_none(self, path: str):
        return self.request("GET", path, allow_404=True)

    def download(self, url: str) -> bytes:
        if not isinstance(url, str) or not url.startswith("https://"):
            raise SyncError(f"下载地址不是 HTTPS: {url!r}")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                length = resp.headers.get("Content-Length")
                if length and int(length) > MAX_OPK_BYTES:
                    raise SyncError(f"OPK 超过大小上限 {MAX_OPK_BYTES} 字节")
                data = resp.read(MAX_OPK_BYTES + 1)
        except urllib.error.URLError as exc:
            raise SyncError(f"下载 Release 资产失败: {exc}") from exc
        if len(data) > MAX_OPK_BYTES:
            raise SyncError(f"OPK 超过大小上限 {MAX_OPK_BYTES} 字节")
        return data


def parse_opk(data: bytes) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "app.json" not in archive.namelist():
                raise SyncError("OPK 根目录缺少 app.json")
            app = json.loads(archive.read("app.json").decode("utf-8-sig"))
    except zipfile.BadZipFile as exc:
        raise SyncError(f"OPK 不是合法 ZIP: {exc}") from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise SyncError(f"OPK 内 app.json 无法解析: {exc}") from exc
    if not isinstance(app, dict):
        raise SyncError("OPK 内 app.json 不是对象")
    for field in ("namespace", "version", "svn"):
        if field not in app:
            raise SyncError(f"OPK 内 app.json 缺少 {field}")
    return app


def decode_content(payload: dict) -> str:
    try:
        return base64.b64decode(payload["content"]).decode("utf-8-sig")
    except (KeyError, ValueError) as exc:
        raise SyncError(f"GitHub contents 响应无法解码: {exc}") from exc


def release_record(namespace: str, tag: str, version: str, svn: int,
                   asset: dict, sha256: str, size: int, release: dict) -> dict:
    record = {
        "channel": "beta" if release.get("prerelease") else "stable",
        "tag": tag,
        "version": version,
        "svn": svn,
        "asset_name": f"{namespace}.opk",
        "download_url": asset.get("browser_download_url", ""),
        "sha256": sha256,
        "size": size,
    }
    if isinstance(release.get("published_at"), str):
        record["published_at"] = release["published_at"]
    body = release.get("body")
    if isinstance(body, str) and body:
        record["changelog"] = body[:4000]
    return record


def build_entry(existing: dict | None, *, namespace: str, repository: str,
                manifest_path: str, tag: str, record: dict) -> dict:
    if existing:
        entry = dict(existing)
    else:
        entry = {
            "$schema": "../../schemas/registry-entry.schema.json",
            "schema_version": 1,
            "namespace": namespace,
            "trust_tier": "community",
            "sync_policy": "pinned",
            "status": "active",
            "default_channel": "stable",
            "override": {"direct_mirrors": []},
            "review_note": "",
        }
    entry["namespace"] = namespace
    entry["repository"] = f"https://github.com/{repository}"
    entry["manifest_path"] = manifest_path
    entry["manifest_ref"] = tag
    entry["sync_policy"] = "pinned"
    entry.setdefault("status", "active")
    entry.setdefault("default_channel", "stable")
    entry.pop("auto_release", None)
    old_releases = [item for item in (entry.get("releases") or [])
                    if isinstance(item, dict) and item.get("tag") != tag]
    entry["releases"] = [record] + old_releases
    entry["releases"] = entry["releases"][:20]
    if not isinstance(entry.get("override"), dict):
        entry["override"] = {"direct_mirrors": []}
    entry.setdefault("review_note", "")
    return entry


def find_release_asset(namespace: str, release: dict) -> dict:
    assets = [a for a in (release.get("assets") or []) if isinstance(a, dict)]
    if namespace:
        matches = [a for a in assets if a.get("name") == f"{namespace}.opk"]
    else:
        matches = [a for a in assets if isinstance(a.get("name"), str) and a["name"].endswith(".opk")]
    if not matches:
        raise SyncError(f"Release {release.get('tag_name')!r} 找不到 {namespace or '任意'}.opk 资产")
    if len(matches) > 1:
        names = ", ".join(str(a.get("name")) for a in matches)
        raise SyncError(f"Release 中有多个 OPK 资产（{names}），请用 namespace 输入指定")
    return matches[0]


def sync(args: argparse.Namespace) -> int:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    api = Api(token)
    repo = args.repo
    tag = args.tag

    release = api.request("GET", f"/repos/{repo}/releases/tags/{urllib.parse.quote(tag, safe='')}")
    asset = find_release_asset(args.namespace, release)
    namespace = args.namespace or str(asset["name"])[:-4]

    entry_path = f"plugins/{namespace}/entry.json"
    entry_url = f"/repos/{MARKET_REPO}/contents/{urllib.parse.quote(entry_path, safe='/')}?ref=main"
    existing_payload = api.get_or_none(entry_url)
    existing = json.loads(decode_content(existing_payload)) if existing_payload else None

    if existing is not None and existing.get("sync_policy") == "auto_release":
        print(f"[{namespace}] {tag}: 市场条目已是 auto_release，不需要 PR。")
        if not args.dry_run and token:
            try:
                api.request("POST", f"/repos/{MARKET_REPO}/dispatches", {
                    "event_type": "plugin-release",
                    "client_payload": {"repository": repo, "tag": tag, "namespace": namespace},
                })
                print("已发送 repository_dispatch: plugin-release")
            except SyncError as exc:
                print(f"仓库 token 无 dispatch 权限，交由 6 小时定时任务刷新：{exc}")
        return 0

    # 确认 manifest 在发布 tag 上可用，并验证 namespace/asset_name。
    manifest_url = (f"/repos/{repo}/contents/{urllib.parse.quote(args.manifest_path, safe='/')}"
                    f"?ref={urllib.parse.quote(tag, safe='')}")
    manifest_payload = api.get_or_none(manifest_url)
    if manifest_payload is None:
        raise SyncError(f"作者仓库 {repo}@{tag} 缺少清单 {args.manifest_path}")
    manifest = json.loads(decode_content(manifest_payload))
    if manifest.get("namespace") != namespace:
        raise SyncError(f"manifest.namespace={manifest.get('namespace')!r} 与 {namespace!r} 不一致")
    release_meta = manifest.get("release") if isinstance(manifest.get("release"), dict) else {}
    if release_meta.get("asset_name") != f"{namespace}.opk":
        raise SyncError("manifest.release.asset_name 必须等于 <namespace>.opk")

    data = api.download(asset.get("browser_download_url", ""))
    if asset.get("size") != len(data):
        raise SyncError(f"资产大小不一致：API {asset.get('size')}，下载 {len(data)}")
    sha256 = hashlib.sha256(data).hexdigest()
    digest = asset.get("digest")
    if isinstance(digest, str) and digest.startswith("sha256:") and digest[7:] != sha256:
        raise SyncError(f"资产摘要不一致：API {digest[7:]}，下载 {sha256}")
    app = parse_opk(data)
    if app.get("namespace") != namespace:
        raise SyncError(f"OPK app.json namespace={app.get('namespace')!r} 与 {namespace!r} 不一致")
    if not isinstance(app.get("version"), str) or not isinstance(app.get("svn"), int):
        raise SyncError("OPK app.json 的 version/svn 类型不合法")

    record = release_record(namespace, tag, app["version"], app["svn"], asset, sha256, len(data), release)
    entry = build_entry(existing,
                        namespace=namespace,
                        repository=repo,
                        manifest_path=args.manifest_path,
                        tag=tag,
                        record=record)
    entry_text = json.dumps(entry, ensure_ascii=False, indent=2) + "\n"

    if args.dry_run:
        print(entry_text)
        print(f"[dry-run] {namespace} {tag} sha256={sha256} size={len(data)}")
        return 0
    if not token:
        raise SyncError("缺少 GH_TOKEN / GITHUB_TOKEN（工作流中请配置 MARKET_TOKEN secret）")

    user = api.request("GET", "/user")
    owner = user.get("login")
    if not owner:
        raise SyncError("无法从 /user 读取当前 GitHub 账号")
    fork_name = MARKET_REPO.split("/")[1]
    fork = f"{owner}/{fork_name}"
    if api.get_or_none(f"/repos/{fork}") is None:
        print(f"未找到 fork {fork}，正在创建……")
        api.request("POST", f"/repos/{MARKET_REPO}/forks", {"default_branch_only": True})
        for _ in range(15):
            time.sleep(2)
            if api.get_or_none(f"/repos/{fork}") is not None:
                break
        else:
            raise SyncError(f"fork {fork} 创建超时，请稍后重试")
    upstream_main = api.request("GET", f"/repos/{MARKET_REPO}/git/ref/heads/main")
    main_sha = upstream_main["object"]["sha"]
    safe_tag = re.sub(r"[^A-Za-z0-9._-]+", "-", tag).strip("-.")
    branch = f"plugin-market-{namespace}-{safe_tag}"[:200]
    branch_ref = f"/repos/{fork}/git/ref/heads/{urllib.parse.quote(branch, safe='')}"
    existing_ref = api.get_or_none(branch_ref)
    if existing_ref:
        api.request("PATCH", branch_ref, {"sha": main_sha, "force": True})
    else:
        api.request("POST", f"/repos/{fork}/git/refs", {"ref": f"refs/heads/{branch}", "sha": main_sha})

    file_path = urllib.parse.quote(entry_path, safe="/")
    existing_in_branch = api.get_or_none(f"/repos/{fork}/contents/{file_path}?ref={urllib.parse.quote(branch, safe='')}")
    put_payload = {
        "message": f"feat(market): 更新 {namespace} 到 v{app['version']} (svn {app['svn']})",
        "content": base64.b64encode(entry_text.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if existing_in_branch:
        put_payload["sha"] = existing_in_branch["sha"]
    api.request("PUT", f"/repos/{fork}/contents/{file_path}", put_payload)

    pulls = api.request("GET", f"/repos/{MARKET_REPO}/pulls?state=open&head={urllib.parse.quote(f'{owner}:{branch}', safe='')}")
    if pulls:
        print(f"PR 已存在：{pulls[0].get('html_url')}")
        return 0
    pr = api.request("POST", f"/repos/{MARKET_REPO}/pulls", {
        "title": f"feat(market): 更新 {namespace} 到 v{app['version']} (svn {app['svn']})",
        "head": f"{owner}:{branch}",
        "base": "main",
        "body": (
            f"由 `{repo}` 的 Release `{tag}` 自动生成。\n\n"
            f"- namespace: `{namespace}`\n"
            f"- version: `{app['version']}` (svn {app['svn']})\n"
            f"- manifest: `{args.manifest_path}` @ `{tag}`\n"
            f"- asset: `{namespace}.opk` ({len(data)} B)\n"
            f"- sha256: `{sha256}`\n"
            f"- release: {release.get('html_url', '')}\n"
        ),
    })
    print(f"已打开 PR：{pr.get('html_url')}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="作者仓库 owner/name")
    parser.add_argument("--tag", required=True, help="已发布的 Release tag")
    parser.add_argument("--manifest-path", default="olivos-plugin.json")
    parser.add_argument("--namespace", default="", help="多插件仓库时指定 namespace；单插件可留空")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        return sync(args)
    except SyncError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
