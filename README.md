# OlivOS 插件市场（OlivOS Plugin Hub）

欢迎提交你的 OlivOS 插件！本仓库是 OlivOS 官方插件市场的**源仓库**：第三方开发者通过向本仓库提交登记条目，让你的插件出现在 OlivOS WebUI 插件市场中，并由官方源索引分发。

本仓库只负责**市场源端**（条目审核、索引聚合与发布）；插件市场的客户端展示、下载与安装由 OlivOS 主仓库实现。

## 提交流程总览

1. 在你的插件仓库根目录添加 [`olivos-plugin.json`](#1-添加-olivos-pluginjson)；
2. 发布一个包含 `<namespace>.opk` 资产的 Release；
3. 向本仓库提交 [`plugins/<namespace>/entry.json`](#3-提交-pluginsnamespaceentryjson) 的 Pull Request。

提交前请先阅读下方的 OPK 规范与准入标准，并在本地运行一次自检脚本。

## 1. 添加 `olivos-plugin.json`

将清单文件放在**你插件仓库的根目录**，用于向市场提供 `app.json` 之外的展示与依赖信息（完整字段规范见 [`schemas/plugin-manifest.schema.json`](schemas/plugin-manifest.schema.json)）：

```json
{
  "$schema": "https://plugin.olivos.run/api/v1/feed/schemas/plugin-manifest.schema.json",
  "schema_version": 1,
  "namespace": "ExamplePlugin",
  "summary": "一句话简介（10–120 字符）",
  "description": "详细说明（可选，上限 8000 字符）",
  "category": "utility",
  "tags": ["example"],
  "license": "MIT",
  "homepage": "https://github.com/ExampleAuthor/ExamplePlugin",
  "repository": "https://github.com/ExampleAuthor/ExamplePlugin",
  "docs": "https://github.com/ExampleAuthor/ExamplePlugin#readme",
  "issues": "https://github.com/ExampleAuthor/ExamplePlugin/issues",
  "compatibility": {
    "min_olivos_svn": 300,
    "min_olivos_version": "1.0.0"
  },
  "dependencies": {
    "plugins": [],
    "optional_plugins": [],
    "conflicts": [],
    "python": []
  },
  "release": {
    "asset_name": "ExamplePlugin.opk"
  }
}
```

要点：

- `namespace` 必须与 `.opk` 内 `app.json` 的 `namespace` 以及 OPK 文件名（去后缀）**大小写完全一致**；
- `category` 可选：`core` / `trpg` / `utility` / `entertainment` / `admin` / `adapter` / `protocol` / `webui` / `other`；
- `summary` 为 10–120 字符的单行纯文本；`license` 使用 SPDX 标识（如 `MIT`、`AGPL-3.0-only`）或 `Proprietary`；
- 所有链接仅允许 `https://`；
- 插件的 `name`、`author`、`version`、`svn`、`compatible_svn`、`priority`、`support` 等以 `.opk` 内真实的 `app.json` 为准，无需在 `olivos-plugin.json` 中重复维护；
- `dependencies.plugins` 填写必需前置插件，`optional_plugins` 填写可选联动插件，`conflicts` 填写冲突插件，`dependencies.python` 声明第三方 Python 库依赖（见下方准入标准）。

## 2. 发布符合规范的 `.opk` Release

在你的 GitHub 仓库发布 Release，并上传 OPK 资产，需满足：

- **文件名**：必须严格等于 `<namespace>.opk`（例如 `ExamplePlugin.opk`）；
- **OPK 结构**：必须是标准平铺结构，根目录直接包含 `app.json` 与 `main.py`；不允许套娃目录、内嵌 OPK/ZIP、符号链接、加密成员、路径穿越或大小写冲突成员；单文件不超过 100 MiB；
- **`app.json`**：必须为 UTF-8 无 BOM 的严格 JSON（禁止 `NaN`/`Infinity`），并包含必填字段 `namespace`、`name`、`author`、`version`、`svn`、`compatible_svn`；
- **`namespace`**：必须是合法 Python 标识符、非 Python 关键字、非 Windows 保留设备名（如 `CON`、`NUL`、`COM1`）；
- **兼容性**：`app.json` 的 `compatible_svn` 必须兼容当前 OlivOS 核心；
- **二进制/脚本文件**：`.exe`、`.dll`、`.pyd`、`.bat`、`.ps1` 等敏感文件会被告警并在安装时要求用户二次确认，请避免无必要的二进制分发；
- **第三方 Python 库**：一期准入**仅允许 Python 标准库 + OlivOS 内置库**（白名单见 [`config/runtime-packages.json`](config/runtime-packages.json)）。请将使用到的内置库写入 `olivos-plugin.json` 的 `dependencies.python`；不在白名单内的必需第三方库会被 CI 拒绝。被 `try ... except ImportError` 保护且标为 `optional: true` 的可选依赖仅提示不阻断；
- **安全**：运行时暂不做沙箱拦截，但仓库准入包含自动化安全扫描与人工审核，并通过 `sha256` 锁定防止过审后 Release 资产被替换。

## 3. 提交 `plugins/<namespace>/entry.json`

在本仓库新增 `plugins/<namespace>/entry.json`（目录名必须与 `namespace` 完全一致），推荐使用 `pinned` 模式：

```json
{
  "$schema": "../../schemas/registry-entry.schema.json",
  "schema_version": 1,
  "namespace": "ExamplePlugin",
  "repository": "https://github.com/ExampleAuthor/ExamplePlugin",
  "manifest_path": "olivos-plugin.json",
  "manifest_ref": "v1.0.0",
  "trust_tier": "community",
  "sync_policy": "pinned",
  "status": "active",
  "default_channel": "stable",
  "releases": [
    {
      "channel": "stable",
      "tag": "v1.0.0",
      "version": "1.0.0",
      "svn": 100,
      "asset_name": "ExamplePlugin.opk",
      "download_url": "https://github.com/ExampleAuthor/ExamplePlugin/releases/download/v1.0.0/ExamplePlugin.opk",
      "size": 12345,
      "sha256": "<64 位小写十六进制 sha256>",
      "changelog": "初始版本"
    }
  ],
  "override": {
    "direct_mirrors": []
  },
  "review_note": ""
}
```

要点：

- `releases` 按发布倒序排列，首条为最新版本；`version`、`svn`、`asset_name` 必须与 `.opk` 内 `app.json` 完全一致；
- `sha256` 与 `size` 对应 Release 中实际 `<namespace>.opk` 资产（本地可用 `sha256sum <namespace>.opk` 或 `Get-FileHash` 计算）；
- `manifest_ref` 建议固定为对应发布 Tag 或 Commit SHA，保证清单不可被静默改写；
- `download_url` 必须为 `https://` 链接；预发布版本可将 `channel` 设为 `beta`；
- 社区作者请将 `trust_tier` 填为 `community`；`official` / `verified` 由市场维护者评定；
- `auto_release` 自动跟踪模式仅面向官方/受信任仓库，由维护者评定，社区投稿请使用 `pinned` 模式。

后续发新版本时，更新 `manifest_ref` 并在 `releases` 顶部追加新版本条目（保留历史版本）即可再次提交 PR。

作者也可以使用 `templates/plugin-repo/` 里的自动 CI 模板：发布 Release 后自动计算 `sha256`、更新/创建 `entry.json` 并向本仓库开 PR。配置 `MARKET_TOKEN` Secret 的步骤见 [`templates/plugin-repo/README.md`](templates/plugin-repo/README.md)。

## 4. 提交前本地自检

需要 Python 3.10+（无第三方依赖），在仓库根目录执行：

```bash
python scripts/validate_entry.py plugins/<namespace>/entry.json
```

脚本会拉取你的 `olivos-plugin.json`、下载最新 OPK 并完成与 CI 相同的检查。更多参数（`--json`、离线 fixture 调试等）可用 `--help` 查看，或参阅 [开发者文档](docs/development.md)。

## 5. PR 检查与审核

`pr-check.yml` 会对变更的 `entry.json` 自动执行：

1. `entry.json` 与作者 `olivos-plugin.json` 的 Schema 校验，以及全局 `namespace` 大小写唯一性检查；
2. 下载 Release 中的 `.opk`，校验体积与 SHA-256；
3. 与 OlivOS `opkAPI` 同标准的安全复检（ZIP 炸弹、路径穿越、符号链接、大小写冲突、套娃包、`app.json`、`main.py` 等）；
4. 跨文件一致性核对（`namespace`、`version`、`svn`、`asset_name` 与 `.opk` 内 `app.json` 一致）；
5. 依赖图检查（必需前置插件已在本仓库登记、无循环依赖）；
6. Python `ast` 导入分析 + 内置 Python 库白名单比对；
7. 输出确定性安全线索（二进制文件、敏感路径、危险调用、混淆特征、外联域名）；若维护者开启了审阅功能，还可能附带只读 AI 初审意见评论到 PR。

以上自动检查全部通过后，仍需市场维护者人工审核并合并。常见失败原因：

- `sha256` / `size` 与 Release 资产不一致；
- `namespace` 与目录名、`olivos-plugin.json` 或 `app.json` 不一致；
- OPK 缺少根目录 `app.json` / `main.py`，或结构不是平铺 OPK；
- `releases` 中的 `version` / `svn` 与 OPK 内 `app.json` 不一致；
- 使用了不在白名单内的必需第三方 Python 库，或漏声明 `dependencies.python`；
- 必需前置插件未在本仓库登记，或存在循环依赖。

## 6. 提交组合包（可选）

组合包（Bundle）用于整理一组可以搭配在一起使用的插件。如果希望分享一套推荐搭配，可以在本仓库新增 `bundles/<bundle_id>/entry.json`（目录名必须与 `bundle_id` 完全一致，`bundle_id` 为 2–48 位小写字母/数字/连字符）：

```json
{
  "$schema": "https://plugin.olivos.run/api/v1/feed/schemas/bundle-entry.schema.json",
  "schema_version": 1,
  "bundle_id": "olivadice-starter",
  "name": "青果骰入门组合",
  "summary": "青果骰核心与常用官方模块的基础搭配。",
  "description": "可选详细说明，介绍组合包适用场景与搭配思路。",
  "tags": ["olivadice", "trpg"],
  "maintainers": [
    {
      "name": "OlivOS-Team",
      "github": "OlivOS-Team",
      "url": "https://github.com/OlivOS-Team"
    }
  ],
  "links": {
    "homepage": "https://github.com/OlivOS-Team/OlivOSPluginHub",
    "repository": "https://github.com/OlivOS-Team/OlivOSPluginHub",
    "docs": "https://github.com/OlivOS-Team/OlivOSPluginHub#readme"
  },
  "plugins": [
    "OlivaDiceCore",
    { "namespace": "OlivaDiceJoy", "note": "推荐搭配的娱乐模块", "optional": true }
  ]
}
```

要点：

- `plugins` 至少 2 项、最多 30 项且不可重复；成员支持以下两种格式并允许混用，不支持其他形态：
  - 字符串：`"OlivaDiceCore"`；
  - 对象：`{ "namespace": "OlivaDiceCore", "note": "可选说明", "optional": true }`；
- 所有成员必须已在 `plugins/` 中登记且状态不是 `blocked` / `unlisted`；
- 组合包必须包含每个成员的必需前置插件，且成员之间不能存在冲突声明（违反时 CI 与构建均会阻断）；
- 本地自检命令：

```bash
python scripts/validate_bundle.py bundles/<bundle_id>/entry.json
```

`pr-check.yml` 会对变更的 `bundles/*/entry.json` 执行 Schema、成员存在性/状态、依赖完整性与冲突校验，通过后由维护者审核合并。组合包摘要会出现在聚合索引 `/api/v1/feed/` 的 `bundles` 字段中，详情位于 `/api/v1/feed/bundles/<bundle_id>.json`。

## 维护者与仓库开发文档

如需修改本仓库的脚本、Schema、配置或 CI 工作流，请参阅 [docs/](docs/README.md)：

- [docs/development.md](docs/development.md)：仓库结构、脚本模块、本地校验/构建命令、测试
- [docs/operations.md](docs/operations.md)：CI 工作流、发布部署、AI 审阅与 COS 同步开关、Secrets/Variables、每日巡检
