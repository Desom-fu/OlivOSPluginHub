import { formatTagLabel, resolveBundleMembers } from "../lib/feed.js";

export default function BundleCard({ bundle, pluginsByNamespace }) {
  const members = resolveBundleMembers(bundle, pluginsByNamespace);
  const preview = members.slice(0, 4);
  const maintainerNames = (bundle.maintainers || []).map((item) => item.name).filter(Boolean);

  return (
    <article className="plugin-card bundle-card" data-spotlight>
      <div className="card-head">
        <h3 className="card-title">
          <a href={`#/bundle/${encodeURIComponent(bundle.bundle_id)}`}>{bundle.name}</a>
        </h3>
        <span className="bundle-count">{members.length} 个插件</span>
      </div>
      <p className="card-meta">
        {bundle.bundle_id}
        {maintainerNames.length ? ` · 整理：${maintainerNames.join(" / ")}` : ""}
      </p>
      <p className="card-summary">{bundle.summary || "暂无简介"}</p>
      {bundle.tags.length ? (
        <div className="tags-row">
          {bundle.tags.map((tag) => (
            <span key={`bundle-tag-${tag}`} className="tag">
              {formatTagLabel(tag)}
            </span>
          ))}
        </div>
      ) : null}
      <div className="bundle-members-preview" aria-label="成员插件预览">
        {preview.map(({ namespace, plugin, optional, note }) =>
          plugin ? (
            <a
              key={`member-${namespace}`}
              href={`#/plugin/${encodeURIComponent(namespace)}`}
              className="bundle-member-chip"
              title={note || plugin.summary || namespace}
            >
              <span>{plugin.name}</span>
              {optional ? <span className="bundle-optional">可选</span> : null}
            </a>
          ) : (
            <span
              key={`member-${namespace}`}
              className="bundle-member-chip is-missing"
              title="当前索引中未找到该插件"
            >
              {namespace}（缺失）
            </span>
          )
        )}
        {members.length > preview.length ? (
          <span className="bundle-member-more">+{members.length - preview.length}</span>
        ) : null}
      </div>
      <div className="card-actions">
        <a href={`#/bundle/${encodeURIComponent(bundle.bundle_id)}`}>查看组合包</a>
        {bundle.links.repository ? (
          <a href={bundle.links.repository} target="_blank" rel="noopener noreferrer">
            相关链接
          </a>
        ) : null}
      </div>
    </article>
  );
}
