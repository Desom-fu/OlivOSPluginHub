import { useMemo, useState } from "react";
import { CATEGORIES, formatDate } from "../lib/feed.js";
import { navigate } from "../lib/router.js";
import PluginCard from "../components/PluginCard.jsx";
import BundleCard from "../components/BundleCard.jsx";

const FEATURED_COUNT = 3;
const FEATURED_BUNDLE_COUNT = 3;

function shuffle(items) {
  const pool = [...items];
  for (let i = pool.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool;
}

function RefreshButton({ seed, label, onClick }) {
  return (
    <button
      type="button"
      className="icon-button"
      onClick={onClick}
      aria-label={label}
      title={label}
    >
      <svg
        key={seed}
        className="refresh-icon"
        width="18"
        height="18"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
      >
        <path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" />
        <path d="M3 3v5h5" />
        <path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16" />
        <path d="M16 16h5v5" />
      </svg>
    </button>
  );
}

export default function HomePage({ index }) {
  const [keyword, setKeyword] = useState("");
  const [featuredSeed, setFeaturedSeed] = useState(0);
  const [bundleSeed, setBundleSeed] = useState(0);
  const plugins = index.plugins;
  const bundles = index.bundles || [];
  const pluginsByNamespace = useMemo(
    () => new Map(plugins.map((plugin) => [plugin.namespace, plugin])),
    [plugins]
  );
  const officialCount = plugins.filter((plugin) => plugin.trust_tier === "official").length;
  const verifiedCount = plugins.filter((plugin) => plugin.trust_tier === "verified").length;
  const communityCount = Math.max(0, plugins.length - officialCount - verifiedCount);

  const categoryCounts = new Map();
  for (const plugin of plugins) {
    for (const category of plugin.categories || [plugin.category]) {
      categoryCounts.set(category, (categoryCounts.get(category) || 0) + 1);
    }
  }

  const featured = useMemo(() => {
    const pool = plugins.filter((plugin) => plugin.status === "active");
    return shuffle(pool).slice(0, FEATURED_COUNT);
  }, [plugins, featuredSeed]);

  const featuredBundles = useMemo(
    () => shuffle(bundles).slice(0, FEATURED_BUNDLE_COUNT),
    [bundles, bundleSeed]
  );

  const handleSearch = (event) => {
    event.preventDefault();
    const trimmed = keyword.trim();
    navigate(trimmed ? `#/plugins?q=${encodeURIComponent(trimmed)}` : "#/plugins");
  };

  return (
    <>
      <section className="home-hero" data-spotlight>
        <h1>OlivOS 插件市场</h1>
        <form className="hero-search" role="search" onSubmit={handleSearch}>
          <input
            type="search"
            name="q"
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            placeholder="搜索插件名称、namespace、作者、标签或简介…"
            aria-label="搜索插件"
          />
          <button type="submit" className="btn btn-primary">
            搜索插件
          </button>
        </form>
      </section>

      <section className="stats-grid" aria-label="市场统计">
        <div className="stat-card" data-spotlight>
          <div className="stat-value">{plugins.length}</div>
          <p className="stat-label">已收录插件</p>
        </div>
        <div className="stat-card" data-spotlight>
          <div className="stat-value">{officialCount} / {verifiedCount} / {communityCount}</div>
          <p className="stat-label">
            官方 / 认证 / 社区
          </p>
        </div>
        <div className="stat-card" data-spotlight>
          <div className="stat-value">{bundles.length}</div>
          <p className="stat-label">已收录组合包</p>
        </div>
        <div className="stat-card" data-spotlight>
          <div className="stat-value">{formatDate(index.generated_at)}</div>
          <p className="stat-label">索引更新时间</p>
        </div>
      </section>

      <section className="section" aria-label="按分类浏览">
        <div className="section-head">
          <h2>按分类浏览</h2>
        </div>
        <div className="category-grid">
          {CATEGORIES.map((category) => {
            const count = categoryCounts.get(category.id) || 0;
            return (
              <a
                key={category.id}
                href={`#/plugins?category=${encodeURIComponent(category.id)}`}
                className={`category-chip${count === 0 ? " is-empty" : ""}`}
                data-spotlight
              >
                <span>{category.label}</span>
                <span className="count">{count}</span>
              </a>
            );
          })}
        </div>
      </section>

      {bundles.length ? (
        <section className="section" aria-label="组合包">
          <div className="section-head">
            <h2>组合包</h2>
            <div className="section-actions">
              <RefreshButton
                seed={bundleSeed}
                label="刷新组合包"
                onClick={() => setBundleSeed((seed) => seed + 1)}
              />
              <a href="#/bundles" className="section-button">
                <span>查看全部组合包</span>
                <span aria-hidden="true">→</span>
              </a>
            </div>
          </div>
          <div className="bundle-grid">
            {featuredBundles.map((bundle) => (
              <BundleCard
                key={bundle.bundle_id}
                bundle={bundle}
                pluginsByNamespace={pluginsByNamespace}
              />
            ))}
          </div>
        </section>
      ) : null}

      <section className="section" aria-label="精选插件">
        <div className="section-head">
          <h2>精选插件</h2>
          <div className="section-actions">
            <RefreshButton
              seed={featuredSeed}
              label="刷新精选插件"
              onClick={() => setFeaturedSeed((seed) => seed + 1)}
            />
            <a href="#/plugins" className="section-button">
              <span>查看全部插件</span>
              <span aria-hidden="true">→</span>
            </a>
          </div>
        </div>
        {featured.length ? (
          <div className="plugin-grid">
            {featured.map((plugin) => (
              <PluginCard key={plugin.namespace} plugin={plugin} />
            ))}
          </div>
        ) : (
          <div className="state-box">
            <h2>当前市场暂无已收录插件</h2>
            <p>插件市场正在建设，欢迎第三方开发者提交插件。</p>
            <a
              href="https://github.com/OlivOS-Team/OlivOSPluginHub"
              target="_blank"
              rel="noopener noreferrer"
              className="btn"
            >
              前往 GitHub 仓库
            </a>
          </div>
        )}
      </section>
    </>
  );
}
