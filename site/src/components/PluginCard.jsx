import { CATEGORY_LABELS, STATUS_LABELS } from "../lib/feed.js";
import { ExternalLink, TrustBadge } from "./Common.jsx";

export default function PluginCard({ plugin }) {
  const latest = plugin.latest;
  const flags = [];
  if (plugin.status !== "active") {
    flags.push(
      <span
        key="status"
        className={`flag ${plugin.status === "blocked" ? "flag-danger" : "flag-warn"}`}
      >
        {STATUS_LABELS[plugin.status] || plugin.status}
      </span>
    );
  }
  if (latest.features.has_webui) {
    flags.push(
      <span key="webui" className="flag">
        含 WebUI
      </span>
    );
  }
  if (latest.audit.has_binaries) {
    flags.push(
      <span key="bin" className="flag flag-warn">
        含二进制文件
      </span>
    );
  }
  if (latest.min_olivos_svn) {
    flags.push(
      <span key="svn" className="flag">
        需 OlivOS SVN ≥ {latest.min_olivos_svn}
      </span>
    );
  }

  return (
    <article className="plugin-card" data-spotlight>
      <div className="card-head">
        <h3 className="card-title">
          <a href={`#/plugin/${encodeURIComponent(plugin.namespace)}`}>{plugin.name}</a>
        </h3>
        <TrustBadge trustTier={plugin.trust_tier} />
      </div>
      <p className="card-meta">
        {plugin.namespace} · {plugin.author || "未知作者"}
      </p>
      <p className="card-summary">{plugin.summary || "暂无简介"}</p>
      <div className="tags-row">
        <span className="tag">{CATEGORY_LABELS[plugin.category] || plugin.category}</span>
        {plugin.tags.map((tag) => (
          <span key={tag} className="tag">
            {tag}
          </span>
        ))}
      </div>
      {flags.length ? <div className="flag-row">{flags}</div> : null}
      <p className="card-version">
        v{latest.version || "?"} · SVN {latest.svn !== null ? latest.svn : "?"}
      </p>
      {plugin.status !== "active" && plugin.status_reason ? (
        <p className="card-version">{plugin.status_reason}</p>
      ) : null}
      <div className="card-actions">
        <a href={`#/plugin/${encodeURIComponent(plugin.namespace)}`}>查看详情</a>
        <ExternalLink href={plugin.links.repository}>源码仓库</ExternalLink>
      </div>
    </article>
  );
}
