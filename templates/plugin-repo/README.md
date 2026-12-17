# 作者仓库自动同步市场 PR 模板

这套模板让插件作者在自己的 GitHub 仓库发布新 Release 后，自动向
`OlivOS-Team/OlivOSPluginHub` 提交或更新 `plugins/<namespace>/entry.json` 的 PR，
不需要手写 `sha256`、`size`、版本号和 `download_url`。

适用场景：`sync_policy: pinned` 的社区 / verified 插件（每次发版自动开 PR，由维护者审核合并）。
已经是 `auto_release` 的条目不需要 PR：脚本会跳过并尝试触发市场仓库的 `plugin-release`
`repository_dispatch`，触发失败时由市场仓库每 24 小时的定时重建兜底。

## 使用步骤

1. 确保作者仓库根目录（或指定路径）有 `olivos-plugin.json`，其中：

   - `namespace` 与 OPK 内 `app.json` 一致；
   - `release.asset_name` 等于 `<namespace>.opk`；
   - 发布 Release 时资产文件名为 `<namespace>.opk`。

2. 复制 `templates/plugin-repo/.github/workflows/market-sync.yml` 到作者仓库的
   `.github/workflows/market-sync.yml`。多插件仓库请修改 `manifest_path`，并在发布事件里
   传入对应 `namespace`（见工作流里的 `workflow_dispatch` 输入或额外拆分 job）。

3. 在作者仓库 **Settings → Secrets and variables → Actions** 新建 Secret：

   - 名称：`MARKET_TOKEN`
   - 值：作者本人的 GitHub PAT，必须能向 `OlivOS-Team/OlivOSPluginHub` 创建 PR：
     - 经典 PAT：`public_repo`（若作者仓库私有，需要 `repo`）；
     - fine-grained PAT：需要对作者 fork 的 Contents + Pull requests 读写，并且能对上游 `OlivOS-Team/OlivOSPluginHub` 提交 PR；只授权 fork 的 fine-grained token 可能在 `POST /repos/OlivOS-Team/OlivOSPluginHub/pulls` 返回 403/422，此时改用经典 PAT。
   - **不要**用仓库自动提供的 `GITHUB_TOKEN`，它无法向其他仓库开 PR。

   首次运行脚本会自动在作者账号下创建 `OlivOSPluginHub` fork，再向该 fork 推分支并开 PR。

4. 推荐同时在插件仓库的发布 CI 里直接调用可复用工作流（不要只靠 `release: published`）：

   ```yaml
   jobs:
     market-sync:
       needs: release
       uses: OlivOS-Team/OlivOSPluginHub/.github/workflows/author-market-sync.yml@main
       with:
         tag: ${{ needs.release.outputs.tag }}
         manifest_path: olivos-plugin.json
         # namespace: ExamplePlugin   # 多插件仓库填写
       secrets:
         MARKET_TOKEN: ${{ secrets.MARKET_TOKEN }}
   ```

   原因：GitHub 规定用仓库自带 `GITHUB_TOKEN` 创建 Release 时，`release: published`
   事件不会触发新的 workflow。直接在发布 job 后调用不受这个限制。手动发布或由人手点
   Release 的仓库可以直接使用上面的 `market-sync.yml` 触发器。

5. 也可以手动验证：Actions 里运行 **Sync plugin to OlivOS Plugin Market**，填 Release
   `tag`，勾选 `dry_run` 先看生成的 `entry.json`。

## 脚本行为

`scripts/sync_market_entry.py` 会：

1. 读取作者仓库指定 Release，选唯一 `.opk` 资产（多插件仓库用 `--namespace` 指定
   `<namespace>.opk`）；
2. 校验资产大小、GitHub `digest`（如返回），下载并计算 `sha256`；
3. 读取 OPK 内 `app.json` 的 `namespace/version/svn`，读取作者仓库指定 tag 上的
   `olivos-plugin.json`，核对 namespace、`release.asset_name`，并要求 manifest 的 `repository`（若填写）归一化后等于触发仓库；
4. 读取市场 `main` 上已有的 `entry.json`（每次写入前重新读取）：

   - 没有就按 `trust_tier: community`、`sync_policy: pinned` 新建；
   - 已有就保留原 `trust_tier/status/override` 等字段，按 `version`/`svn` 排序合并 `releases`（旧版本不会排到最新），同一 tag 去重、最多保留 20 条，`manifest_ref` 取排序后的最新 tag；若现有条目的 `repository` 与调用仓库不一致则拒绝同步，防止受信任插件被指向其他仓库；
   - 若已有条目是 `auto_release`：跳过 PR，尝试发 `repository_dispatch`，无权限则等定时重建。

5. 在作者 fork 上按 namespace 复用分支（`plugin-market-<namespace>-<main_sha前8位>`）：有开放 PR 且分支存在时直接复用其分支、不 force-reset，并把当前 `main` 的维护者字段（`trust_tier/status/override/review_note` 等）与发布记录合并进待提交 entry；无开放 PR 时若碰到已关闭 PR 的旧分支则派生新的确定性分支，从当前 `main` 重新开始；同步期间 `main` 条目被删除、切为 `auto_release` 或改为其他仓库时立即中止/跳过。两个发布并发同步时通过 409/422 重试合并到同一分支和 PR，PR 标题/正文会同步更新为当前版本。

脚本只依赖 Python 3.11 标准库；不修改作者仓库源码，也不直接合并市场 PR。

## 注意

- `olivos-plugin.json` 的 `summary` 必须 10–120 字符（通常直接用 `app.json.info`）；
  详细 `description`、`tags` 等字段按市场 schema 填写。
- 公开仓库才能由维护者审核与拉取；OPK 与 manifest 都必须在该 Release tag 可访问。
- 模板只负责 `pinned` 条目的版权/摘要/依赖校验前数据填充；PR 仍会跑市场仓库的
  `validate`、安全扫描与人工审核。`trust_tier` 的 `verified`/`official` 由维护者评定。
- 自动生成的 PR 不会修改已有条目的 `review_note`；如果条目当前是 `blocked`/`unlisted`，
  脚本保留原状态，维护者应先处理状态再合并新版本。
