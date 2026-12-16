# plugins

本目录存放插件市场登记条目，每个插件一个目录，目录名必须与插件 `namespace` 完全一致（大小写敏感）：

```text
plugins/
└── <namespace>/
    └── entry.json
```

- 请不要在本目录放置脚本、二进制或 OPK 文件；`.opk` 产物托管在作者仓库的 GitHub Release。
- 提交前请阅读仓库根目录 [README.md](../README.md) 中的作者提交指南与准入标准。
- 本地自检命令（使用示例 fixture 时）：

```bash
python scripts/validate_entry.py plugins/<namespace>/entry.json
```
