import { formatDateTime } from "../lib/feed.js";
import logoUrl from "../assets/logo.png";

const LINKS = [
  { label: "GitHub 仓库", href: "https://github.com/OlivOS-Team/OlivOSPluginHub" },
  { label: "作者提交指南", href: "https://github.com/OlivOS-Team/OlivOSPluginHub#readme" },
  { label: "聚合索引 API", href: "api/v1/feed/" },
  { label: "开源许可证", href: "https://github.com/OlivOS-Team/OlivOSPluginHub/blob/main/LICENSE" },
];

export default function AboutPage({ index }) {
  return (
    <div className="about-page">
      <section className="detail-card about-hero">
        <img className="about-logo" src={logoUrl} alt="OlivOS" width="56" height="56" />
        <div>
          <h1>关于 OlivOS 插件市场</h1>
        </div>
      </section>

      <section className="detail-card about-quote-card">
        <blockquote className="about-quote">
          <p>世界是属于每一个人的。要创造一个充满逻辑并尊重每一个人的世界。</p>
          <footer>
            ——А. Бабуров, А. Гутнов, И. Лежава и др. 《Новый элемент расселения: на пути к новому городу》 . Москва: Стройиздат, A.D. 1966.
          </footer>
        </blockquote>
      </section>

      <section className="detail-card about-section">
        <h2>站点说明</h2>
        <p className="detail-description about-text">
          OlivOS 插件市场是由 OlivOS 团队提供的官方插件更新服务，提供浏览、搜索、筛选与配套接口功能。
        </p>
        <p className="detail-description about-text">
          本站点仅发布在 plugin.olivos.run 。
        </p>
        <ul className="info-list about-info-list">
          <li>数据源：OlivOS 官方插件源（OlivOSPluginHub）</li>
          <li>维护者：OlivOS-Team / OlivOSPluginHubAdmin</li>
          <li>已收录插件：{index.plugins.length} 个</li>
          <li>索引更新时间：{formatDateTime(index.generated_at)}</li>
        </ul>
      </section>

      <section className="detail-card about-section">
        <h2>相关链接</h2>
        <div className="about-links">
          {LINKS.map((link) => (
            <a
              key={link.label}
              className="btn"
              href={link.href}
              target="_blank"
              rel="noopener noreferrer"
            >
              {link.label}
            </a>
          ))}
        </div>
      </section>
    </div>
  );
}
