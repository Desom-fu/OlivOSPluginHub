import { useEffect, useMemo, useState } from "react";
import {
  CATEGORY_LABELS,
  STATUS_LABELS,
  fetchBundleDetail,
  formatTagLabel,
  resolveBundleMembers,
  safeUrl,
} from "../lib/feed.js";
import { ExternalLink, StateBox, TrustBadge } from "../components/Common.jsx";
import StarMapTrigger from "../components/StarMapTrigger.jsx";
import StarMapModal from "../components/StarMapModal.jsx";

const bundleDetailCache = new Map();

function BundleSection({ title, children }) {
  return (
    <section className="detail-card detail-section">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export default function BundleDetailPage({ index, bundleId }) {
  const summary = index.bundles.find((item) => item.bundle_id === bundleId) || null;
  const pluginsByNamespace = useMemo(
    () => new Map(index.plugins.map((plugin) => [plugin.namespace, plugin])),
    [index.plugins]
  );
  const [state, setState] = useState({ status: "idle", detail: null, error: "" });
  const [reloadKey, setReloadKey] = useState(0);
  const [starMapOpen, setStarMapOpen] = useState(false);

  useEffect(() => {
    if (!summary) return undefined;
    const cached = bundleDetailCache.get(bundleId);
    if (cached) {
      setState({ status: "ready", detail: cached, error: "" });
      return undefined;
    }
    let cancelled = false;
    setState({ status: "loading", detail: null, error: "" });
    fetchBundleDetail(bundleId)
      .then((detail) => {
        bundleDetailCache.set(bundleId, detail);
        if (!cancelled) setState({ status: "ready", detail, error: "" });
      })
      .catch((error) => {
        if (!cancelled) {
          setState({
            status: "error",
            detail: null,
            error: error && error.message ? error.message : "网络请求失败",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [bundleId, summary, reloadKey]);

  if (!summary) {
    return (
      <div className="detail-page">
        <a href="#/bundles" className="back-link section-button">
          <span aria-hidden="true">←</span>
          <span>返回组合包列表</span>
        </a>
        <StateBox
          title="未找到组合包"
          message={`当前索引中不存在组合包「${bundleId || "未指定"}」。`}
          action={
            <a href="#/bundles" className="btn">
              返回组合包列表
            </a>
          }
        />
      </div>
    );
  }

  const detail = state.detail;
  const bundle = {
    ...summary,
    ...(detail || {}),
    links: {
      ...summary.links,
      ...((detail && detail.links) || {}),
    },
    plugins: detail && detail.plugins && detail.plugins.length ? detail.plugins : summary.plugins,
  };
  const members = resolveBundleMembers(bundle, pluginsByNamespace);
  const maintainerNames = (bundle.maintainers || []).map((item) => item.name).filter(Boolean);
  const links = [
    [bundle.links.homepage, "主页"],
    [bundle.links.repository, "相关仓库"],
    [bundle.links.docs, "文档"],
  ].filter(([url]) => safeUrl(url));

  return (
    <div className="detail-page">
      <a href="#/bundles" className="back-link section-button">
        <span aria-hidden="true">←</span>
        <span>返回组合包列表</span>
      </a>

      <section className="detail-card">
        <div className="detail-header">
          <div>
            <h1>{bundle.name}</h1>
            <p className="detail-meta">
              {bundle.bundle_id} · {maintainerNames.length ? maintainerNames.join(" / ") : "未知整理者"} · {members.length} 个插件
            </p>
          </div>
        </div>
        <p className="detail-summary">{bundle.summary || "暂无简介"}</p>
        {bundle.tags.length ? (
          <div className="tags-row">
            {bundle.tags.map((tag) => (
              <span key={`bundle-tag-${tag}`} className="tag">
                {formatTagLabel(tag)}
              </span>
            ))}
          </div>
        ) : null}
        {links.length ? (
          <div className="detail-links">
            {links.map(([url, label]) => (
              <ExternalLink key={label} href={url} className="btn btn-sm">
                {label}
              </ExternalLink>
            ))}
          </div>
        ) : null}
      </section>

      {state.status === "loading" ? (
        <section className="detail-card">
          <p className="muted">正在加载组合包详情…</p>
        </section>
      ) : null}

      {state.status === "error" ? (
        <BundleSection title="详情加载失败">
          <p className="muted">
            无法读取 bundles/{bundleId}.json：{state.error}。以下展示索引中已有的概要信息。
          </p>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              bundleDetailCache.delete(bundleId);
              setReloadKey((key) => key + 1);
            }}
          >
            重试加载详情
          </button>
        </BundleSection>
      ) : null}

      {detail && detail.description && detail.description.trim() ? (
        <BundleSection title="简介">
          <p className="detail-description">{detail.description}</p>
        </BundleSection>
      ) : null}

      {detail && detail.maintainers && detail.maintainers.length ? (
        <BundleSection title="整理者">
          <ul className="info-list">
            {detail.maintainers.map((maintainer, indexNo) => (
              <li key={`${maintainer.name || "m"}-${indexNo}`}>
                <strong>{maintainer.name || "未命名维护者"}</strong>
                {maintainer.github ? (
                  <>
                    {" · "}
                    <ExternalLink
                      href={`https://github.com/${encodeURIComponent(maintainer.github)}`}
                    >
                      @{maintainer.github}
                    </ExternalLink>
                  </>
                ) : maintainer.url ? (
                  <>
                    {" · "}
                    <ExternalLink href={maintainer.url}>{maintainer.url}</ExternalLink>
                  </>
                ) : null}
              </li>
            ))}
          </ul>
        </BundleSection>
      ) : null}

      <StarMapTrigger
        label="打开星图 - 组合包插件关系可视化"
        onClick={() => setStarMapOpen(true)}
      />

      <BundleSection title={`包含插件（${members.length}）`}>
        <div className="bundle-plugin-list">
          {members.map(({ namespace, plugin, note, optional }) => {
            if (!plugin) {
              return (
                <div key={`missing-${namespace}`} className="bundle-plugin-item is-missing">
                  <strong>{namespace}</strong>
                  <p className="muted">该插件未在当前市场索引中找到，可能尚未上架或已移除。</p>
                </div>
              );
            }
            const latest = plugin.latest;
            return (
              <article key={`member-${namespace}`} className="bundle-plugin-item" data-spotlight>
                <div className="bundle-plugin-head">
                  <h3>
                    <a href={`#/plugin/${encodeURIComponent(plugin.namespace)}`}>{plugin.name}</a>
                  </h3>
                  <div className="bundle-plugin-badges">
                    <TrustBadge trustTier={plugin.trust_tier} />
                    {optional ? <span className="flag">可选</span> : null}
                    {plugin.status !== "active" ? (
                      <span
                        className={`flag ${
                          plugin.status === "blocked" ? "flag-danger" : "flag-warn"
                        }`}
                      >
                        {STATUS_LABELS[plugin.status] || plugin.status}
                      </span>
                    ) : null}
                  </div>
                </div>
                <p className="card-meta">
                  {plugin.namespace} · {plugin.author || "未知作者"} · v
                  {latest.version || "?"}({latest.svn !== null ? latest.svn : "?"})
                </p>
                <p className="card-summary">{plugin.summary || "暂无简介"}</p>
                <div className="tags-row">
                  {(plugin.categories || [plugin.category]).map((category) => (
                    <span key={`category-${category}`} className="tag">
                      {CATEGORY_LABELS[category] || category}
                    </span>
                  ))}
                </div>
                {note ? <p className="bundle-plugin-note">组合说明：{note}</p> : null}
                <div className="card-actions">
                  <a href={`#/plugin/${encodeURIComponent(plugin.namespace)}`}>查看插件详情</a>
                </div>
              </article>
            );
          })}
        </div>
      </BundleSection>

      {starMapOpen ? (
        <StarMapModal
          open={starMapOpen}
          onClose={() => setStarMapOpen(false)}
          plugins={index.plugins}
          rootNamespaces={bundle.plugins.map((ref) => ref.namespace).filter(Boolean)}
          title={`${bundle.name} 星图`}
          rootLegendLabel="组合包成员"
          resetLabel="回到组合包位置"
        />
      ) : null}
    </div>
  );
}
