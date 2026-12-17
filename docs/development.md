# 开发指南

本仓库只承载 OlivOS 插件市场的**源端**能力：协议 Schema、源配置、校验/构建脚本与 CI；不包含 OlivOS 核心 WebUI / API 代码。

## 目录结构

```text
.
├── .github/
│   ├── CODEOWNERS
│   └── workflows/
│       ├── pr-check.yml          # PR 准入校验 + 可选的审阅报告评论
│       ├── publish-index.yml     # 合并后构建 dist/ 并发布 GitHub Pages（可选同步 COS）
│       └── health-check.yml      # 每日巡检资产可达性与 SHA-256
├── config/
│   ├── source.json               # 本源基础信息
│   ├── mirrors.json              # 公共镜像代理与测速探针清单
│   ├── runtime-packages.json     # OlivOS 内置 Python 第三方库白名单
│   ├── probe.txt                 # 测速探针内容（sha256 与 mirrors.json 对应）
│   └── probe.bin                 # probe Release 资产用的同一内容
├── docs/                         # 维护者与贡献者文档
├── plugins/
│   ├── README.md
│   └── <namespace>/entry.json    # 插件登记条目
├── bundles/
│   ├── README.md
│   └── <bundle_id>/entry.json    # 组合包登记条目
├── schemas/
│   ├── plugin-manifest.schema.json
│   ├── registry-entry.schema.json
│   ├── bundle-entry.schema.json
│   ├── market-index.schema.json
│   └── mirrors.schema.json
├── scripts/
│   ├── schema_validation.py      # 零依赖 JSON Schema 子集校验器与严格 JSON 加载
│   ├── http_util.py              # 仅 HTTPS + 逐跳重定向校验的下载工具
│   ├── opk_scan.py               # OPK 安全扫描 / 元数据提取 / AST 导入分析
│   ├── market_registry.py        # 配置 / 条目 / 列表 / 白名单 / 依赖图公共逻辑
│   ├── validate_entry.py         # 条目与配置校验 CLI
│   ├── validate_bundle.py        # 组合包条目校验 CLI
│   ├── build_index.py            # 聚合索引构建 CLI
│   ├── ai_review.py              # 确定性安全线索 + 可选 AI 初审
│   ├── health_check.py           # 每日巡检
│   └── sync_cos.py               # 可选 COS 同步
├── site/                         # Vite + React 前端项目（根目录插件市场 SPA）
│   ├── package.json
│   ├── vite.config.js
│   ├── index.html                # Vite 入口
│   ├── public/CNAME              # Pages 自定义域名 plugin.olivos.run
│   └── src/                      # React 组件、页面、数据层与样式
├── templates/plugin-repo/        # 作者仓库自动同步 entry.json PR 的 CI 模板
└── tests/
    ├── test_market_source.py     # 离线单元测试（fixture 构造）
    └── test_site_preview.py      # 前端预览目录与 HTTP 服务测试
```

## 技术约定

- 根目录前端使用 **Vite + React**（Node.js 24，构建产物 `site/dist/` 已加入 `.gitignore`）；通过同源 `api/v1/feed/` 读取数据，不引入运行时外部 CDN。
- 脚本仅依赖 Python 3.10+ 标准库；唯一可选第三方依赖是 `sync_cos.py` 使用的 `cos-python-sdk-v5`（仅配置 COS 同步时由 CI 安装）。
- 所有 JSON 文件强制 **UTF-8 无 BOM**、严格 JSON（拒绝 `NaN`/`Infinity`）；输出统一使用 `http_util.dumps_pretty`（2 空格缩进、UTF-8、`allow_nan=False`）。
- 所有网络下载仅允许 `https://`，拒绝内嵌凭据，逐跳校验重定向（最多 5 跳），并流式执行字节上限。
- `scripts/opk_scan.py` 的校验规则应与 OlivOS 主仓库 `core/opkAPI.py` 保持同标准；修改准入规则时需同步更新 `schemas/`、脚本与 `tests/`。
- `config/runtime-packages.json` 的白名单来源为 OlivOS 主仓库 `pyproject.toml` 与 `hook_pack.py`；`pending_confirmation` 中的库待实测确认后再决定是否加入白名单。

## 脚本模块

| 脚本 | 职责 |
| --- | --- |
| `schema_validation.py` | 轻量 JSON Schema（draft 2020-12 常用子集）校验器与严格 JSON 加载 |
| `http_util.py` | 安全 HTTPS 请求、重定向校验、限额下载、GitHub URL 辅助函数 |
| `opk_scan.py` | OPK ZIP 安全扫描、`app.json` 校验、二进制清单、Python AST 导入分析、安全线索提取 |
| `market_registry.py` | 配置校验、条目/组合包发现、运行时白名单匹配、依赖图（存在性/循环/最小 SVN）与组合包依赖/冲突公共校验 |
| `validate_entry.py` | 条目/配置校验 CLI（`pr-check` 与本地自检入口） |
| `validate_bundle.py` | 组合包条目校验 CLI（Schema、成员登记/状态、必需前置依赖与冲突声明全部阻断） |
| `build_index.py` | 聚合构建 `dist/`：复制 Vite 前端构建产物 `site/dist/`（含 `index.html`、`assets/`、`CNAME`），构建期生成 `dist/api/v1/index.html` 与 `dist/api/v1/feed/index.html`（相同的聚合索引原始 JSON 数据），并生成 `plugins/<namespace>.json`、`bundles/<bundle_id>.json`、`mirrors.json`、`schemas/` |
| `preview_site.py` | 本地预览服务：自动执行 Vite 构建并用静态服务器模拟 Pages 路径，支持 `--data live/demo/real`，同步组合包详情快照 |
| `ai_review.py` | 确定性安全线索汇总 + 可选 OpenAI 兼容接口初审（只读，仅生成报告文本） |
| `health_check.py` | 检查已发布插件市场聚合索引中 active 插件资产的可达性与 SHA-256 |
| `sync_cos.py` | 可选：将 `dist/` 同步到腾讯云 COS，并可将官方/指定插件 OPK 上传后回写 `direct_urls` |

## 本地校验与构建

```bash
# 1) 校验配置与全部条目（联网会抓取作者 manifest、下载最新 OPK 并做安全扫描）
python scripts/validate_entry.py --all

# 1.5) 校验全部组合包（离线结构检查可加 --offline；联网会校验成员依赖与冲突）
python scripts/validate_bundle.py --all

# 2) 构建 Vite + React 前端（输出到 site/dist/）
(cd site && npm install && npm run build)

# 3) 本地构建聚合索引与站点到 dist/
python scripts/build_index.py --dist-dir dist

# 4) 全量离线单元测试
python -m unittest discover -s tests -v
```

### 构建产物布局

`build_index.py` 每次构建会清空并重建 `dist/`（`dist/` 已被 `.gitignore` 忽略）；`site/` 是 Vite + React 前端项目，`site/dist/` 是它的构建产物（已忽略），`api/v1/index.html` 与 `api/v1/feed/index.html` 聚合索引原始 JSON 数据由脚本在构建期生成：

```text
dist/
├── CNAME                             # 来自 site/public/CNAME（经 Vite 复制到 site/dist/）
├── index.html                        # 来自 site/dist/index.html（Vite + React 入口）
├── assets/*                          # 来自 site/dist/assets/（带 hash 的 JS/CSS）
└── api/
    └── v1/
        ├── index.html                # 构建期生成：聚合索引原始 JSON 数据（与 feed/index.html 相同）
        └── feed/
            ├── index.html            # 构建期生成：聚合索引原始 JSON 数据（/api/v1/feed/ 直接提供）
            ├── plugins/<ns>.json     # 插件详情
            ├── bundles/<bundle_id>.json  # 组合包详情
            ├── mirrors.json          # 镜像与探针配置
            └── schemas/*.json        # JSON Schema
```

> GitHub Pages 是静态托管，无法配置对后端生效的 HTTP 301/302 重定向（前端 meta refresh/JS 跳转只对浏览器有效）。因此 `/api/v1/` 与 `/api/v1/feed/` 直接返回相同的原始 JSON 数据；若未来需要真正的 HTTP 重定向，需要在前置代理（Cloudflare Worker、COS、Nginx 等）上配置。

对外 API 基地址由 `config/source.json` 的 `site_url` 决定，当前为 `https://plugin.olivos.run/api/v1/feed`（用于生成 `detail_url` 与 `mirrors_url`）；本地可用 `--public-base-url` 覆盖。

### 本地预览站点

根目录 `site/` 是 Vite + React 单页插件市场，通过同源 `api/v1/feed/` 读取数据。本地可用：

```bash
# 首次需安装前端依赖
(cd site && npm install)

# 真实数据预览（默认：从线上 https://plugin.olivos.run/api/v1/feed/ 拉取当前市场快照）
python scripts/preview_site.py
# 打开 http://127.0.0.1:8000/

# 演示数据预览（生成 29 个示例插件，不访问网络）
python scripts/preview_site.py --data demo

# 本地构建数据预览（调用 build_index.py，需要可访问作者清单与 OPK 资产）
python scripts/preview_site.py --data real

# 已有 site/dist 时可不重复构建前端
python scripts/preview_site.py --skip-frontend-build
```

说明：
- 默认 `--data live` 会把线上当前聚合索引、全部插件详情、`mirrors.json` 与 Schema 快照写入 `.preview/dist/`，前端仍通过同源相对路径请求本地快照，不直接跨域请求生产域名；
- 演示数据文件：`scripts/preview_demo_data.json`；
- `.preview/` 与 `site/node_modules/`、`site/dist/` 已加入 `.gitignore`；
- 单独调试前端可运行 `cd site && npm run dev`（Vite Dev Server 不提供 `/api/v1/feed/` 数据，联调请使用 `preview_site.py`）。

### `validate_entry.py` 参数

| 参数 | 说明 |
| --- | --- |
| `paths...` | 仅校验指定 `plugins/<namespace>/entry.json` 或 `plugins/<namespace>/` 目录（不传则校验全部） |
| `--root DIR` | 市场仓库根目录（默认脚本所在仓库） |
| `--offline` | 不发起网络请求（配合 `--manifest-dir` / `--asset-fixture-dir` 可完整离线校验） |
| `--manifest-dir DIR` | 从本地 `<DIR>/<namespace>.json` 读取 `olivos-plugin.json` fixture |
| `--asset-fixture-dir DIR` | 从本地 `<DIR>/<namespace>-<tag>.opk` 或 `<namespace>.opk` 读取 OPK fixture |
| `--skip-asset` | 跳过 OPK 下载与扫描（仍校验结构/配置） |
| `--all-releases` | 下载并扫描 `releases` 中全部版本（默认仅最新一条） |
| `--json` | 输出机器可读 JSON 报告 |
| `--manifest-timeout` / `--asset-timeout` | 覆盖网络超时（秒） |

### `build_index.py` 参数

| 参数 | 说明 |
| --- | --- |
| `--root DIR` | 市场仓库根目录 |
| `--dist-dir DIR` | 输出目录（默认 `<root>/dist`） |
| `--public-base-url URL` | 对外访问基地址（默认取 `config/source.json` 的 `site_url`，用于生成 `detail_url` / `mirrors_url`） |
| `--offline` | 离线构建 |
| `--manifest-dir` / `--asset-fixture-dir` | 离线构建用的本地 manifest / OPK fixture |
| `--now ISO8601` | 覆盖 `generated_at`（用于确定性测试） |

构建时会对所有条目重新校验（下载资产、核对 SHA-256、OPK 扫描、导入白名单、依赖图），并按 `schemas/market-index.schema.json` 校验最终聚合索引；同时校验全部组合包（成员必须已登记且为 active/deprecated、必需前置插件必须在组合包内、成员之间不得声明冲突），将摘要写入索引 `bundles` 字段并输出 `bundles/<bundle_id>.json` 详情。`auto_release` 模式会通过 GitHub API 拉取 Release 并下载资产计算 `sha256`。

## 测试

`tests/test_market_source.py` 使用 `unittest` + 临时目录构造 fixture 仓库（复制 `schemas/`、`config/` 并构造最小 `site/dist`），`tests/test_site_preview.py` 覆盖演示数据与预览 HTTP 服务，在完全离线的情况下覆盖：

- Schema/严格 JSON/配置校验；
- 条目校验（通过、SHA-256 篡改、版本不一致、三方库白名单、可选导入、依赖缺失/循环、BOM、嵌套包/路径穿越、二进制与安全线索）；
- 组合包校验（字符串/对象混用成员、重复/未知/blocked 成员、必需前置依赖缺失、成员冲突、错误形态拒绝）与构建产物 `bundles` 输出；
- `ai_review.py` 确定性报告（`--no-ai`）；
- `build_index.py` 聚合输出与 Schema 校验；
- `sync_cos.py` dry-run；
- `health_check.py` 成功/篡改检测（mock 下载）。

新增脚本或修改规则时请同步补充离线测试。
