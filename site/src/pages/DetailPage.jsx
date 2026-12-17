import { useEffect, useState } from "react";
import {
  CATEGORY_LABELS,
  STATUS_LABELS,
  fetchDetail,
  formatTagLabel,
  isCategoryTag,
  formatBytes,
  formatDate,
  formatDateTime,
  safeUrl,
  shortHash,
} from "../lib/feed.js";
import { ExternalLink, TrustBadge } from "../components/Common.jsx";
import StarMapTrigger from "../components/StarMapTrigger.jsx";
import StarMapModal from "../components/StarMapModal.jsx";

const detailCache = new Map();

function Screenshot({ url, alt }) {
  const [failed, setFailed] = useState(false);
  if (failed) return null;
  return (
    <figure>
      <img
        src={url}
        alt={alt}
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
      />
    </figure>
  );
}

function DetailSection({ title, children }) {
  return (
    <section className="detail-card detail-section">
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export default function DetailPage({ index, namespace, backHash }) {
  const plugin = index.plugins.find((item) => item.namespace === namespace) || null;
  const [state, setState] = useState({ status: "loading", detail: null, error: "" });
  const [reloadKey, setReloadKey] = useState(0);
  const [starMapOpen, setStarMapOpen] = useState(false);

  useEffect(() => {
    if (!plugin) return undefined;
    const cached = detailCache.get(namespace);
    if (cached) {
      setState({ status: "ready", detail: cached, error: "" });
      return undefined;
    }
    let cancelled = false;
    setState({ status: "loading", detail: null, error: "" });
    fetchDetail(namespace)
      .then((detail) => {
        detailCache.set(namespace, detail);
        if (!cancelled) setState({ status: "ready", detail, error: "" });
      })
      .catch((error) => {
        if (!cancelled) {
          setState({
            status: "error",
            detail: null,
            error: error && error.message ? error.message : "未知错误",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [namespace, plugin, reloadKey]);

  if (!plugin) {
    return (
      <div className="state-box">
        <h2>未找到该插件</h2>
        <p>市场索引中没有 namespace 为 {namespace} 的插件。</p>
        <a href="#/plugins" className="btn">
          返回插件
        </a>
      </div>
    );
  }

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
  if (latest.features.has_menu) {
    flags.push(
      <span key="menu" className="flag">
        含菜单
      </span>
    );
  }
  if (latest.features.has_schedule) {
    flags.push(
      <span key="schedule" className="flag">
        含定时任务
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
      <span
        key="svn"
        className="flag"
        title={`需 OlivOS SVN ≥ ${latest.min_olivos_svn}`}
        aria-label={`需 OlivOS SVN ≥ ${latest.min_olivos_svn}`}
      >
        {latest.min_olivos_svn}+
      </span>
    );
  }

  const links = [
    [plugin.links.homepage, "主页"],
    [plugin.links.repository, "源码仓库"],
    [plugin.links.docs, "文档"],
    [plugin.links.issues, "问题反馈"],
    [plugin.links.forum, "论坛"],
  ].filter(([url]) => safeUrl(url));

  const relatedBundles = (index.bundles || []).filter((bundle) =>
    (bundle.plugins || []).some((ref) => ref.namespace === plugin.namespace)
  );

  const detail = state.detail;

  return (
    <div className="detail-page">
      <a href={backHash || "#/plugins"} className="back-link section-button">
        <span aria-hidden="true">←</span>
        <span>返回插件</span>
      </a>

      <section className="detail-card">
        <div className="detail-header">
          <div>
            <h1>{plugin.name}</h1>
            <p className="detail-meta">
              {plugin.namespace} · {plugin.author || "未知作者"} · v{latest.version || "?"}({latest.svn !== null ? latest.svn : "?"})
            </p>
          </div>
          <TrustBadge trustTier={plugin.trust_tier} />
        </div>
        <p className="detail-summary">{plugin.summary || "暂无简介"}</p>
        <div className="tags-row">
          {(plugin.categories || [plugin.category]).map((category) => (
            <span key={`category-${category}`} className="tag">
              {CATEGORY_LABELS[category] || category}
            </span>
          ))}
          {plugin.tags
            .filter((tag) => !isCategoryTag(tag))
            .map((tag) => (
              <span key={`tag-${tag}`} className="tag">
                {formatTagLabel(tag)}
              </span>
            ))}
        </div>
        {flags.length ? <div className="flag-row">{flags}</div> : null}
        {plugin.status !== "active" && plugin.status_reason ? (
          <p className="card-version">状态说明：{plugin.status_reason}</p>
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
          <p className="muted">正在加载插件详情…</p>
        </section>
      ) : null}

      {state.status === "error" ? (
        <DetailSection title="详情加载失败">
          <p className="muted">
            无法读取 plugins/{plugin.namespace}.json：{state.error}。以下展示索引中已有的概要信息。
          </p>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              detailCache.delete(namespace);
              setReloadKey((key) => key + 1);
            }}
          >
            重试加载详情
          </button>
        </DetailSection>
      ) : null}

      <DetailSection title="简介">
        <p className="detail-description">
          {detail && typeof detail.description === "string" && detail.description.trim()
            ? detail.description
            : plugin.summary || "暂无描述"}
        </p>
      </DetailSection>

      {detail && Array.isArray(detail.maintainers) && detail.maintainers.length ? (
        <DetailSection title="维护者">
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
        </DetailSection>
      ) : null}

      <StarMapTrigger
        label="打开星图 - 插件关系可视化"
        onClick={() => setStarMapOpen(true)}
      />

      {detail && Array.isArray(detail.screenshots)
        ? (() => {
            const screenshots = detail.screenshots.map(safeUrl).filter(Boolean);
            if (!screenshots.length) return null;
            return (
              <DetailSection title="预览图">
                <div className="screenshot-grid">
                  {screenshots.map((url, indexNo) => (
                    <Screenshot
                      key={url}
                      url={url}
                      alt={`${plugin.name} 预览图 ${indexNo + 1}`}
                    />
                  ))}
                </div>
              </DetailSection>
            );
          })()
        : null}

      <DetailSection title="依赖">
        {latest.dependencies.plugins.length ||
        latest.dependencies.optional_plugins.length ||
        latest.dependencies.conflicts.length ||
        latest.dependencies.python.length ? (
          <>
            {latest.dependencies.plugins.length ? (
              <ul className="info-list">
                {latest.dependencies.plugins.map((dep) => (
                  <li key={`req-${dep.namespace}`}>
                    必需前置: {dep.namespace}
                    {dep.min_svn ? ` (SVN ≥ ${dep.min_svn})` : ""}
                    {dep.reason ? ` — ${dep.reason}` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
            {latest.dependencies.optional_plugins.length ? (
              <ul className="info-list">
                {latest.dependencies.optional_plugins.map((dep) => (
                  <li key={`opt-${dep.namespace}`}>
                    可选联动: {dep.namespace}
                    {dep.min_svn ? ` (SVN ≥ ${dep.min_svn})` : ""}
                    {dep.reason ? ` — ${dep.reason}` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
            {latest.dependencies.conflicts.length ? (
              <ul className="info-list">
                {latest.dependencies.conflicts.map((item) => (
                  <li key={`conf-${item.namespace}`}>
                    冲突插件: {item.namespace}
                    {item.reason ? ` — ${item.reason}` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
            {latest.dependencies.python.length ? (
              <ul className="info-list">
                {latest.dependencies.python.map((item) => (
                  <li key={`py-${item.package}`}>
                    Python: {item.package}
                    {item.import_name && item.import_name !== item.package
                      ? ` (import ${item.import_name})`
                      : ""}
                    {item.specifier ? ` ${item.specifier}` : ""}
                    {item.optional ? " · 可选" : ""}
                    {item.reason ? ` — ${item.reason}` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : (
          <p className="muted">无前置插件或第三方 Python 依赖。</p>
        )}
      </DetailSection>

      {relatedBundles.length ? (
        <DetailSection title="所属组合包">
          <ul className="info-list">
            {relatedBundles.map((bundle) => (
              <li key={bundle.bundle_id}>
                <a href={`#/bundle/${encodeURIComponent(bundle.bundle_id)}`}>{bundle.name}</a>
                {bundle.summary ? <span className="muted"> · {bundle.summary}</span> : null}
              </li>
            ))}
          </ul>
        </DetailSection>
      ) : null}

      {(() => {
        const versions =
          detail && Array.isArray(detail.versions) && detail.versions.length
            ? detail.versions
            : plugin.versions;
        if (!versions.length) return null;
        return (
          <DetailSection title="版本历史">
            <ul className="version-list">
              {versions.map((version) => {
                const assetUrl = safeUrl(version.asset && version.asset.origin_url);
                return (
                  <li className="version-item" key={`${version.version || version.tag}-${version.svn}`}>
                    <div className="version-head">
                      <strong>v{version.version || version.tag || "?"}</strong>
                      <span className="flag">
                        {version.channel === "beta" ? "beta" : "stable"}
                      </span>
                      <span className="muted">
                        SVN {version.svn !== undefined && version.svn !== null ? version.svn : "?"}
                      </span>
                      {version.published_at ? (
                        <span className="muted">{formatDate(version.published_at)}</span>
                      ) : null}
                      {assetUrl ? <ExternalLink href={assetUrl}>Release 资产</ExternalLink> : null}
                    </div>
                    {version.changelog ? (
                      <p className="version-changelog">{version.changelog}</p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </DetailSection>
        );
      })()}

      <DetailSection title="安全审计">
        <ul className="info-list">
          <li>CI 检查: {latest.audit.ci_passed ? "通过" : "未通过"}</li>
          <li>检查时间: {formatDateTime(latest.audit.checked_at)}</li>
          <li>
            二进制/脚本文件:{" "}
            {latest.audit.has_binaries ? latest.audit.binary_files.join(", ") || "有" : "无"}
          </li>
          <li>资产文件名: {latest.asset.filename || "未知"}</li>
          <li>资产体积: {formatBytes(latest.asset.size)}</li>
          <li>
            SHA-256:{" "}
            <span className="code" title={latest.asset.sha256 || ""}>
              {shortHash(latest.asset.sha256)}
            </span>
          </li>
          {safeUrl(latest.asset.origin_url) ? (
            <li>
              <ExternalLink href={latest.asset.origin_url} className="btn btn-sm">
                打开 Release 资产
              </ExternalLink>
            </li>
          ) : null}
        </ul>
      </DetailSection>

      {starMapOpen ? (
        <StarMapModal
          open={starMapOpen}
          onClose={() => setStarMapOpen(false)}
          plugins={index.plugins}
          rootNamespaces={[plugin.namespace]}
          title={`${plugin.name} 星图`}
          rootLegendLabel="当前插件"
          resetLabel="回到当前插件位置"
        />
      ) : null}
    </div>
  );
}
