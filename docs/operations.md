# 运维与 CI 指南

本文件面向仓库维护者，说明 `.github/workflows/` 中的 CI、发布部署、可选开关与日常运维操作。

## CI 工作流总览

| 工作流 | 触发条件 | 作用 |
| --- | --- | --- |
| `pr-check.yml` | Pull Request 修改 `plugins/**`、`bundles/**`、`schemas/**`、`config/**`、`scripts/**`、`site/**` 或工作流自身 | 校验变更条目/组合包与配置、构建 Vite + React 前端；可选生成审阅报告评论到 PR |
| `publish-index.yml` | push 到 `main` 且修改上述路径、每天北京时间 04:00（UTC 20:00）定时、`repository_dispatch` 类型 `plugin-release`、手动 `workflow_dispatch` | 构建前端、全量校验、构建 `dist/`、可选同步 COS，并部署到 GitHub Pages |
| `health-check.yml` | 每日定时（UTC 03:17）及手动 `workflow_dispatch` | 巡检已发布插件市场聚合索引中 active 插件资产的可达性与 SHA-256 |

所有工作流使用 Python 3.11 与 Node.js 24（`site/` 前端构建）；`GITHUB_TOKEN` 用于提高 GitHub API 请求额度。

## `pr-check.yml`

权限：`contents: read`、`pull-requests: write`。

### `validate` job

1. 运行 `python scripts/validate_entry.py --all --offline --skip-asset`：校验 `config/`、`schemas/` 与仓库内全部条目的结构与配置；并运行 `python scripts/validate_bundle.py --all --offline` 校验全部组合包结构；
2. 运行 `python -m unittest discover -s tests -v`：离线单元测试（市场校验 fixture、站点预览与作者模板）；
3. 计算 PR 中变更的 `plugins/*/entry.json` 列表；如有变更，运行 `python scripts/validate_entry.py <changed entries>`：抓取作者 manifest、下载最新 OPK、校验体积与 SHA-256，并执行安全扫描、`app.json` 一致性、依赖图、AST 导入与白名单检查；
4. 计算 PR 中变更的 `bundles/*/entry.json` 列表；如有变更，运行 `python scripts/validate_bundle.py <changed bundles>`：抓取成员 manifest 校验必需前置插件完整性（缺失阻断）与成员冲突声明（阻断）。

### `frontend` job

- 使用 Node.js 24 与 `actions/setup-node@v7`，在 `site/` 目录执行 `npm ci && npm run build`，验证 Vite + React 前端可以正常构建。

### `ai-review` job

- 依赖 `validate` 成功。
- **显式开关**：仅当仓库 Variable `AI_REVIEW_ENABLED` 等于 `true` 时运行；未设置或设为其他值默认关闭（不运行、不生成/不评论报告）。
- 权限仅 `contents: read` + `pull-requests: write`，AI 审阅不能写仓库或合并 PR；最终合并权始终归人类维护者。
- 对变更条目运行 `scripts/ai_review.py`：
  - 始终生成确定性扫描报告（二进制文件、敏感路径、危险调用、混淆特征、外联域名、第三方导入等）；
  - 若配置了 `AI_REVIEW_API_KEY` Secret，则再调用 OpenAI 兼容接口生成 AI 初审意见（输入中的源码被明确标记为不可信数据，防范提示词注入）；未配置 Key 时仅保留确定性报告；
  - 报告写入 `$GITHUB_STEP_SUMMARY`，并用 `gh pr comment` 评论到 PR。

AI 审阅相关环境变量（`scripts/ai_review.py`）：

| 变量 | 说明 |
| --- | --- |
| `AI_REVIEW_API_KEY` 或 `OPENAI_API_KEY` | OpenAI 兼容接口 Key；未配置则跳过 AI 调用 |
| `AI_REVIEW_BASE_URL` | 接口基地址，默认 `https://api.openai.com/v1`（脚本仅允许 HTTPS） |
| `AI_REVIEW_MODEL` | 模型名，默认 `gpt-4o-mini` |

脚本级也可用 `--no-ai` 强制只输出确定性报告，`--json` 输出机器可读结果。

## `publish-index.yml`

权限：`contents: read`、`pages: write`、`id-token: write`；使用 `pages` 并发组避免并发发布。

### 触发方式（含 `auto_release` 定时刷新）

`publish-index.yml` 在以下任一情况下运行：

- push 到 `main` 且修改 `plugins/**`、`bundles/**`、`schemas/**`、`config/**`、`scripts/**`、`site/**` 或工作流自身；
- 定时 `schedule`：`0 20 * * *`（UTC 20:00，即北京时间每天 04:00），用于拉取 `auto_release` 条目作者仓库的新 Release；
- `repository_dispatch`：`event_type = plugin-release`（可由作者仓库发布后携带市场 PAT 触发）；
- 手动 `workflow_dispatch`（`reason` 仅记录，不改变构建行为）。

因此 `auto_release` 条目最迟在作者发布后约 24 小时反映到线上 feed；若要即时生效，作者仓库在
Release 后用带 `OlivOS-Team/OlivOSPluginHub` 权限的 token 调用
`POST /repos/OlivOS-Team/OlivOSPluginHub/dispatches`（见 `templates/plugin-repo/` 模板与
Desom-OlivaDice-Plugin 的 `plugin-release.yml`）。

构建脚本对 GitHub Releases API、作者 manifest 和 OPK 下载的瞬时错误（HTTP 429/5xx、超时、网络层失败）做最多 3 次指数退避重试（约 1.5s / 3s），4xx 等永久错误立即失败；避免单次 API 抖动导致每日构建失败、索引过时到次日。

### `build` job

1. 使用 Node.js 24 在 `site/` 执行 `npm ci && npm run build`，构建 Vite + React 前端到 `site/dist/`；
2. `python scripts/validate_entry.py --all`：在线全量校验所有条目；
3. `python scripts/build_index.py --dist-dir dist`：生成：
   - `dist/index.html`、`dist/assets/*`（来自 Vite 构建产物 `site/dist/`）
   - `dist/CNAME`（来自 `site/public/CNAME`）
   - `dist/api/v1/index.html`（聚合索引原始 JSON 数据，与 `feed/index.html` 相同）
   - `dist/api/v1/feed/index.html`（聚合索引原始 JSON 数据，符合 `schemas/market-index.schema.json`）
   - `dist/api/v1/feed/plugins/<namespace>.json`
   - `dist/api/v1/feed/bundles/<bundle_id>.json`
   - `dist/api/v1/feed/mirrors.json`
   - `dist/api/v1/feed/schemas/*.schema.json`
4. **可选 COS 同步**（见下文「COS 同步」）；
5. 配置并上传 GitHub Pages artifact。

### `deploy` job

将 Pages artifact 部署到 GitHub Pages（自定义域名地址 `https://plugin.olivos.run/`；仓库内 `site/public/CNAME` 会经 Vite 复制为 `site/dist/CNAME`，再由 `build_index.py` 复制为发布根目录的 `CNAME` 文件）：

- 根路径 `/`：Vite + React 构建的单页插件市场；
- `/api/v1/`：直接返回聚合索引的原始 JSON 数据（与 `/api/v1/feed/` 相同）；
- `/api/v1/feed/`：由目录默认文件 `index.html` 直接提供聚合索引的原始 JSON 数据（`build_index.py` 构建期生成，含可选 `bundles` 摘要数组），同目录还包含 `plugins/`、`bundles/`、`mirrors.json`、`schemas/`。

> GitHub Pages 不支持服务端 HTTP 重定向（前端 meta refresh/JS 对后端客户端无效），所以这里不采用跳转，而是让 `/api/v1/` 与 `/api/v1/feed/` 返回同一份原始 JSON 数据，保证后端程序访问任一地址都能直接拿到接口数据。若未来必须使用 HTTP 301/302，需要在前置代理（Cloudflare Worker、COS、Nginx 等）配置。

`/api/v1/index.html` 与 `/api/v1/feed/index.html` 均由 `build_index.py` 在构建期生成，不存入仓库；`site/` 目录为 Vite + React 前端源码，`site/dist/` 为构建产物（已忽略）。

**首次部署前需确认**：仓库 **Settings → Pages → Source** 选择 **GitHub Actions**。

对外 API 基地址由 `config/source.json` 的 `site_url` 决定，当前为 `https://plugin.olivos.run/api/v1/feed`（也可在本地构建时用 `build_index.py --public-base-url` 覆盖）。

### 自定义域名配置

要让 Pages 使用 `plugin.olivos.run`，需完成以下配置：

1. **DNS**：在 `olivos.run` 的 DNS 服务商添加记录：
   - 类型：`CNAME`
   - 主机记录：`plugin`
   - 记录值：`olivos-team.github.io`
2. **仓库设置**：`Settings → Pages → Custom domain` 填入 `plugin.olivos.run` 并保存；等待 DNS 校验通过后，建议勾选 **Enforce HTTPS**。
3. **CNAME 文件**：仓库中 [site/public/CNAME](../site/public/CNAME) 内容为 `plugin.olivos.run`，Vite 构建时复制到 `site/dist/CNAME`，经 `build_index.py` 再复制到 `dist/CNAME`，保证后续 Pages Actions 部署持续保留自定义域名。

> 配置自定义域名后，原 `https://olivos-team.github.io/OlivOSPluginHub/` 地址通常会由 GitHub 自动跳转到 `https://plugin.olivos.run/`；文档与索引中使用的所有绝对地址（`site_url`、Schema `$id` 等）均已切换为 `https://plugin.olivos.run/...`。

### 镜像探针 Release

`config/mirrors.json` 的 `probe.github_release_target` 指向本仓库标签为 `probe` 的 Release 资产 `probe.bin`。首次启用镜像测速前，维护者需手动：

1. 创建标签为 `probe` 的 Release；
2. 将 `config/probe.bin` 上传为资产名 `probe.bin`。

其内容与 `config/probe.txt` 相同（`hello world`），SHA-256 为 `b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9`，与 `mirrors.json` 的 `probe.expected_sha256` 一致（`validate_entry.py` 会校验 `config/probe.txt`、`config/probe.bin` 与该哈希）。

## `health-check.yml`

权限：`contents: read`、`issues: write`。

1. 拉取线上聚合索引（`https://plugin.olivos.run/api/v1/feed/`）；
2. 对 `status == "active"` 的插件检查最新资产 `origin_url`：可达性、体积、SHA-256（通过 `scripts/health_check.py`，并发 4，临时文件校验后清理）；
3. 若无异常，仅输出健康结果；
4. 若有异常，通过 `gh` 查找已打开且标题为「插件市场资产完整性巡检异常」的 `security-alert` 标签 Issue：存在则追加评论，不存在则新建 Issue。报告内容包含异常插件、版本、失败原因与资产 URL。

本地复现：

```bash
python scripts/health_check.py --index-path dist/api/v1/feed/index.html --json
# 或指定远端
python scripts/health_check.py --index-url https://plugin.olivos.run/api/v1/feed/ --json
```

`health_check.py` 完成检查即返回 0（异常记录在 JSON 的 `failures` 中，供工作流创建 Issue）；内部错误返回 2。

## COS 同步

由 `publish-index.yml` 中的 `Sync dist to COS (optional)` 步骤执行，需同时满足：

1. 仓库 Variable `COS_SYNC_ENABLED` 设为 `true`（**未设置或非 `true` 默认关闭**）；
2. 四个 Secrets `COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_REGION`、`COS_BUCKET` 均已配置。

满足后 CI 会安装 `cos-python-sdk-v5` 并运行：

```bash
python scripts/sync_cos.py --dist-dir dist --with-assets
```

`sync_cos.py --with-assets` 的行为：

- 按 `dist/` 内相对路径上传 `api/v1/feed/index.html`、`api/v1/feed/mirrors.json`、`api/v1/feed/plugins/*.json`、`api/v1/feed/schemas/*.json` 到 COS（对象键前缀取可选 Variable `COS_PREFIX`）；
- 对 `trust_tier == official` 的插件（以及 `--namespaces ns1,ns2` 额外指定的插件），下载最新 OPK 并上传到 `plugins/<namespace>/<tag>/<filename>`，生成直链 `https://<bucket>.cos.<region>.myqcloud.com/<key>`，将其插入索引与详情的 `direct_urls` 首位后再上传索引文件。

注意：`--with-assets` 会改写 `dist/api/v1/feed/index.html` 与 `dist/api/v1/feed/plugins/*.json`（写入 COS 直链），随后 Pages artifact 也基于改写后的 `dist/` 上传。未启用开关时不会发生任何 COS 访问。

本地 dry-run（不访问 COS，仅打印将上传的对象，需要设置上述 COS 环境变量用于生成路径）：

```bash
python scripts/sync_cos.py --dist-dir dist --dry-run
```

## 作者仓库自动同步模板

`templates/plugin-repo/` 提供给插件作者的自动 CI 模板：

- `.github/workflows/market-sync.yml`：作者仓库侧调用示例（`release: published` / 手动 `workflow_dispatch`）；
- `.github/workflows/author-market-sync.yml`：本仓库提供的可复用工作流（`workflow_call`，供作者仓库 `uses`）；
- `scripts/sync_market_entry.py`：读取作者 Release、下载 OPK、校验 `sha256`/`size`/`app.json`、
  更新或新建 `plugins/<namespace>/entry.json`，并自动 fork + 开 PR；已有 `auto_release` 条目则跳过 PR；
- `README.md`：`MARKET_TOKEN` Secret 配置、多插件仓库 `namespace`/`manifest_path` 用法与注意事项。

模板不会使用 `GITHUB_TOKEN` 去跨仓库开 PR；作者需要在自己的仓库配置 `MARKET_TOKEN`。使用
`GITHUB_TOKEN` 创建 Release 时 `release: published` 事件不会触发新 workflow，推荐在发布 job 后直接
`uses: OlivOS-Team/OlivOSPluginHub/.github/workflows/author-market-sync.yml@main`。

## Secrets / Variables 配置汇总

在仓库 **Settings → Secrets and variables → Actions** 中配置：

| 名称 | 类型 | 默认 | 用途 |
| --- | --- | --- | --- |
| `AI_REVIEW_ENABLED` | Variable | 关闭 | 审阅总开关：仅当设为 `true` 时运行 `ai-review` job；未设置或设为其他值默认关闭 |
| `AI_REVIEW_API_KEY` | Secret | 无 | 可选，OpenAI 兼容接口 Key；未配置则跳过 AI 初审，仅保留确定性报告 |
| `AI_REVIEW_BASE_URL` | Variable | `https://api.openai.com/v1` | 可选，AI 接口基地址 |
| `AI_REVIEW_MODEL` | Variable | `gpt-4o-mini` | 可选，AI 模型名 |
| `COS_SYNC_ENABLED` | Variable | 关闭 | COS 同步总开关：仅当设为 `true` 且四个 COS Secrets 齐全时上传；未设置或设为其他值默认关闭 |
| `COS_SECRET_ID` / `COS_SECRET_KEY` / `COS_REGION` / `COS_BUCKET` | Secret | 无 | 可选，COS 同步所需凭据与存储桶配置 |
| `COS_PREFIX` | Variable | 空 | 可选，COS 对象键前缀 |

GitHub Actions 自动提供的 `GITHUB_TOKEN` 无需手动配置，用于 GitHub API 请求与 PR 评论、创建 Issue。

## 权限与 CODEOWNERS

- `.github/CODEOWNERS` 将 `*` 以及 `/config/`、`/schemas/`、`/scripts/`、`/.github/` 指定给团队 `@OlivOS-Team/olivospluginhubadmin`；
- 该团队需在本仓库拥有至少 **Write** 权限且至少包含 1 名成员，CODEOWNERS 才会生效；
- 可在仓库 Branch protection / Ruleset 中勾选 **Require review from Code Owners** 强制团队审核。
