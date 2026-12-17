# bundles

本目录存放插件市场组合包（Bundle）条目：一组可以搭配在一起使用的插件集合。每个组合包一个目录，目录名必须与 `bundle_id` 完全一致：

```text
bundles/
└── <bundle_id>/
    └── entry.json
```

- 组合包只保存元数据，不包含插件代码、OPK 文件或版本号；成员版本与下载信息仍由 `plugins/<namespace>/entry.json` 提供。
- 组合包至少包含 2 个、最多 30 个插件，成员不可重复。
- 每个成员可以是插件 `namespace` 字符串，也可以是对象 `{ "namespace": "...", "note": "...", "optional": true }`，两种形式允许混用，但不支持其他形态。
- 成员插件必须已经在市场仓库登记且不能是 `blocked` / `unlisted` 状态。
- 每个成员的必需前置插件必须包含在组合包内，且成员之间不能存在冲突声明。
- 提交前请阅读根目录 [README.md](../README.md) 中的「提交组合包」说明，并运行本地自检：

```bash
python scripts/validate_bundle.py bundles/<bundle_id>/entry.json
```
