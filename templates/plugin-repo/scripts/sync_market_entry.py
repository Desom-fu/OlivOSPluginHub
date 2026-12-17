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
MAX_APP_JSON_BYTES = 1024 * 1024
NAMESPACE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
USER_AGENT = "olivos-market-sync-template"


class SyncError(Exception):
    pass


def validate_namespace(namespace: object) -> str:
    if not isinstance(namespace, str) or not namespace or len(namespace) > 128:
        raise SyncError("namespace 必须为 1-128 字符")
    if not NAMESPACE_RE.fullmatch(namespace):
        raise SyncError(f"namespace 不符合注册表标识符格式: {namespace!r}")
    return namespace


def normalize_repository_url(repository: str) -> str:
    value = repository.strip().rstrip("/")
    prefix = "https://github.com/"
    if value.lower().startswith(prefix):
        value = value[len(prefix):]
    return value.strip("/").lower()


def check_repository_match(existing: dict | None, repository: str) -> None:
    if existing is None:
        return
    registered = existing.get("repository")
    if not isinstance(registered, str) or normalize_repository_url(registered) != normalize_repository_url(repository):
        raise SyncError(
            f"namespace 已登记为仓库 {registered!r}，拒绝由 {repository!r} 同步（不能覆盖受信任插件的来源）"
        )


def check_manifest_repository(manifest: dict, repository: str) -> None:
    value = manifest.get("repository")
    if value is None:
        return
    if not isinstance(value, str) or not value.strip() \
            or normalize_repository_url(value) != normalize_repository_url(repository):
        raise SyncError(f"manifest.repository={value!r} 与触发仓库 {repository!r} 不一致")


def validate_app_metadata(app: dict) -> tuple[str, int]:
    version = app.get("version")
    if not isinstance(version, str) or not version.strip() or len(version) > 64:
        raise SyncError("OPK app.json 的 version 必须为 1-64 字符非空字符串")
    svn = app.get("svn")
    if not isinstance(svn, int) or isinstance(svn, bool) or svn < 0:
        raise SyncError("OPK app.json 的 svn 必须为非负整数（不能是布尔值）")
    return version, svn


def version_sort_key(record: dict) -> tuple:
    version = record.get("version")
    version_text = version.strip() if isinstance(version, str) else ""
    match = re.match(r"^([0-9]+(?:\.[0-9]+)*)(.*)$", version_text)
    if match:
        numeric = tuple(int(part) for part in match.group(1).split("."))
        suffix = match.group(2)
    else:
        numeric = ()
        suffix = version_text
    is_prerelease = suffix.startswith("-") or record.get("channel") == "beta"
    svn = record.get("svn")
    svn_value = svn if isinstance(svn, int) and not isinstance(svn, bool) and svn >= 0 else -1
    published = record.get("published_at")
    published_value = published if isinstance(published, str) else ""
    # stable（非预发布）排在相同数字版本的 prerelease 前面
    return (numeric, 0 if is_prerelease else 1, suffix, svn_value, published_value)


MODERATOR_FIELDS = (
    "trust_tier", "status", "status_reason", "default_channel", "override", "review_note",
)


def merge_entry_from_main(branch_existing: dict | None, main_entry: dict | None) -> dict | None:
    if branch_existing is None:
        return None
    if main_entry is None:
        return branch_existing
    merged = dict(branch_existing)
    for key in MODERATOR_FIELDS:
        if key in main_entry:
            merged[key] = main_entry[key]
        else:
            merged.pop(key, None)
    releases_by_tag: dict[str, dict] = {}
    for source in (main_entry.get("releases"), branch_existing.get("releases")):
        if isinstance(source, list):
            for item in source:
                if isinstance(item, dict) and isinstance(item.get("tag"), str):
                    releases_by_tag[item["tag"]] = item
    if releases_by_tag:
        merged["releases"] = list(releases_by_tag.values())
    return merged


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
            try:
                info = archive.getinfo("app.json")
            except KeyError as exc:
                raise SyncError("OPK 根目录缺少 app.json") from exc
            if info.file_size < 0 or info.file_size > MAX_APP_JSON_BYTES:
                raise SyncError(f"OPK 内 app.json 解压大小超过上限 {MAX_APP_JSON_BYTES} 字节")
            with archive.open(info) as stream:
                raw = stream.read(MAX_APP_JSON_BYTES + 1)
            if len(raw) > MAX_APP_JSON_BYTES:
                raise SyncError(f"OPK 内 app.json 解压大小超过上限 {MAX_APP_JSON_BYTES} 字节")
            app = json.loads(raw.decode("utf-8-sig"))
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
    merged = [record] + old_releases
    merged.sort(key=version_sort_key, reverse=True)
    entry["releases"] = merged[:20]
    entry["manifest_ref"] = entry["releases"][0]["tag"]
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
    if not isinstance(release, dict):
        raise SyncError(f"读取 Release {tag} 返回了非对象响应")
    asset = find_release_asset(args.namespace, release)
    namespace = args.namespace or str(asset["name"])[:-4]
    validate_namespace(namespace)

    entry_path = f"plugins/{namespace}/entry.json"
    entry_url = f"/repos/{MARKET_REPO}/contents/{urllib.parse.quote(entry_path, safe='/')}?ref=main"

    def fetch_main_entry() -> dict | None:
        payload = api.get_or_none(entry_url)
        if payload is None:
            return None
        try:
            obj = json.loads(decode_content(payload))
        except ValueError as exc:
            raise SyncError(f"市场条目 {entry_path} 不是合法 JSON: {exc}") from exc
        if not isinstance(obj, dict):
            raise SyncError(f"市场条目 {entry_path} 不是 JSON 对象")
        return obj

    existing = fetch_main_entry()
    check_repository_match(existing, repo)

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
                print(f"仓库 token 无 dispatch 权限，交由 24 小时定时任务刷新：{exc}")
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
    manifest_repository = manifest.get("repository")
    if manifest_repository is not None:
        check_manifest_repository(manifest, repo)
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
    version, svn = validate_app_metadata(app)

    record = release_record(namespace, tag, version, svn, asset, sha256, len(data), release)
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

    def open_pulls():
        pulls = api.request("GET", f"/repos/{MARKET_REPO}/pulls?state=open&per_page=100")
        if not isinstance(pulls, list):
            return []
        prefix = f"plugin-market-{namespace}-"
        return [
            pr for pr in pulls
            if isinstance(pr, dict)
            and isinstance(pr.get("head"), dict)
            and isinstance(pr["head"].get("user"), dict)
            and pr["head"]["user"].get("login") == owner
            and isinstance(pr["head"].get("ref"), str)
            and pr["head"]["ref"].startswith(prefix)
        ]

    upstream_main = api.request("GET", f"/repos/{MARKET_REPO}/git/ref/heads/main")
    if not isinstance(upstream_main, dict):
        raise SyncError("读取上游 main 引用返回了非对象响应")
    main_sha = str(upstream_main["object"]["sha"])
    file_path = urllib.parse.quote(entry_path, safe="/")

    def branch_ref_path(branch_name: str) -> str:
        return f"/repos/{fork}/git/ref/heads/{urllib.parse.quote(branch_name, safe='')}"

    def create_or_reuse_branch(branch_name: str, sha: str) -> None:
        if api.get_or_none(branch_ref_path(branch_name)) is not None:
            return
        try:
            api.request("POST", f"/repos/{fork}/git/refs", {
                "ref": f"refs/heads/{branch_name}",
                "sha": sha,
            })
        except SyncError as exc:
            if "HTTP 422" not in str(exc) or api.get_or_none(branch_ref_path(branch_name)) is None:
                raise

    def choose_branch(current_main_sha: str):
        # 有开放 PR 且分支仍在：直接复用，不 reset，保留 PR 中已有提交。
        for pr in open_pulls():
            name = pr["head"]["ref"]
            if api.get_or_none(branch_ref_path(name)) is not None:
                return name, pr
        base = f"plugin-market-{namespace}-{current_main_sha[:8]}"
        candidate = base
        for _ in range(6):
            ref = api.get_or_none(branch_ref_path(candidate))
            if ref is None:
                create_or_reuse_branch(candidate, current_main_sha)
                return candidate, None
            ref_sha = ref.get("object", {}).get("sha") if isinstance(ref, dict) else None
            if ref_sha == current_main_sha:
                # 同一 main 上的空分支（并发运行刚创建）可安全复用。
                return candidate, None
            # 无开放 PR 但分支带旧提交：来自已关闭/已合并 PR，换一个确定性新分支从头开始。
            digest = hashlib.sha256(
                f"{candidate}:{ref_sha}:{current_main_sha}".encode("utf-8")
            ).hexdigest()[:8]
            candidate = f"{base}-{digest}"
        raise SyncError("无法为当前 main 创建干净的市场同步分支")

    branch, _ = choose_branch(main_sha)
    put_done = False
    for attempt in range(6):
        latest_main = fetch_main_entry()
        if existing is not None and latest_main is None:
            raise SyncError("上游市场条目在同步期间被删除，已中止，避免重新创建已删除条目")
        check_repository_match(latest_main, repo)
        if latest_main is not None and latest_main.get("sync_policy") == "auto_release":
            print(f"[{namespace}] {tag}: 上游条目已切为 auto_release，跳过 PR。")
            return 0
        if api.get_or_none(branch_ref_path(branch)) is None:
            fresh_main = api.request("GET", f"/repos/{MARKET_REPO}/git/ref/heads/main")
            if not isinstance(fresh_main, dict):
                raise SyncError("读取上游 main 引用返回了非对象响应")
            main_sha = str(fresh_main["object"]["sha"])
            branch, _ = choose_branch(main_sha)

        branch_payload = api.get_or_none(
            f"/repos/{fork}/contents/{file_path}?ref={urllib.parse.quote(branch, safe='')}"
        )
        branch_existing: dict | None
        if branch_payload:
            branch_text = decode_content(branch_payload)
            try:
                branch_obj = json.loads(branch_text)
            except ValueError as exc:
                raise SyncError(f"分支中的 {entry_path} 不是合法 JSON: {exc}") from exc
            if not isinstance(branch_obj, dict):
                raise SyncError(f"分支中的 {entry_path} 不是 JSON 对象")
            check_repository_match(branch_obj, repo)
            if branch_obj.get("sync_policy") == "auto_release":
                print(f"[{namespace}] {tag}: 分支条目已是 auto_release，跳过 PR。")
                return 0
            branch_existing = merge_entry_from_main(branch_obj, latest_main)
        else:
            branch_existing = latest_main
        if branch_existing is not None:
            check_repository_match(branch_existing, repo)

        entry = build_entry(branch_existing,
                            namespace=namespace,
                            repository=repo,
                            manifest_path=args.manifest_path,
                            tag=tag,
                            record=record)
        entry_text = json.dumps(entry, ensure_ascii=False, indent=2) + "\n"
        put_payload = {
            "message": f"feat(market): 更新 {namespace} 到 v{version} (svn {svn})",
            "content": base64.b64encode(entry_text.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if branch_payload:
            put_payload["sha"] = branch_payload["sha"]
        try:
            api.request("PUT", f"/repos/{fork}/contents/{file_path}", put_payload)
            put_done = True
            break
        except SyncError as exc:
            msg = str(exc)
            if "HTTP 404" in msg:
                # 分支被删除：重新选择基于当前 main 的新分支。
                time.sleep(0.5 * (attempt + 1))
                continue
            if "HTTP 409" in msg or "HTTP 422" in msg:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise
    if not put_done:
        raise SyncError("并发更新 entry.json 失败（重试 6 次仍冲突）")

    pr_payload = {
        "title": f"feat(market): 更新 {namespace} 到 v{version} (svn {svn})",
        "head": f"{owner}:{branch}",
        "base": "main",
        "body": (
            f"由 `{repo}` 的 Release `{tag}` 自动生成。\n\n"
            f"- namespace: `{namespace}`\n"
            f"- version: `{version}` (svn {svn})\n"
            f"- manifest: `{args.manifest_path}` @ `{tag}`\n"
            f"- asset: `{namespace}.opk` ({len(data)} B)\n"
            f"- sha256: `{sha256}`\n"
            f"- release: {release.get('html_url', '')}\n"
        ),
    }
    pulls = open_pulls()
    if pulls:
        pr = pulls[0]
        api.request("PATCH", f"/repos/{MARKET_REPO}/pulls/{pr['number']}", {
            "title": pr_payload["title"],
            "body": pr_payload["body"],
        })
        print(f"PR 已存在并已更新：{pr.get('html_url')}")
        return 0
    try:
        pr = api.request("POST", f"/repos/{MARKET_REPO}/pulls", pr_payload)
    except SyncError as exc:
        # 两个同 namespace 的同步同时走到创建 PR 时，复用并更新已存在的那个 PR。
        if "HTTP 422" in str(exc):
            pulls = open_pulls()
            if pulls:
                existing_pr = pulls[0]
                api.request("PATCH", f"/repos/{MARKET_REPO}/pulls/{existing_pr['number']}", {
                    "title": pr_payload["title"],
                    "body": pr_payload["body"],
                })
                print(f"PR 已存在并已更新：{existing_pr.get('html_url')}")
                return 0
        raise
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
