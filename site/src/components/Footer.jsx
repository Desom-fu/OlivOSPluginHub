import { formatDateTime } from "../lib/feed.js";

export default function Footer({ index, loadStatus }) {
  let updatedText = "正在加载索引…";
  if (index) {
    updatedText = `索引更新：${formatDateTime(index.generated_at)} · 共 ${index.plugins.length} 个插件`;
  } else if (loadStatus === "error") {
    updatedText = "索引加载失败";
  }

  return (
    <footer className="site-footer">
      <div className="container footer-inner">
        <div className="footer-info">
          <p className="footer-brand">OlivOS 插件市场</p>
          <p className="muted">{updatedText}</p>
        </div>
        <nav className="footer-links" aria-label="相关链接">
          <a href="api/v1/feed/" target="_blank" rel="noopener noreferrer">
            聚合索引 API
          </a>
          <a
            href="https://github.com/OlivOS-Team/OlivOSPluginHub"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub 仓库
          </a>
        </nav>
      </div>
    </footer>
  );
}
