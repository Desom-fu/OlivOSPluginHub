import { useEffect, useMemo, useState } from "react";
import { buildBundleSearchText } from "../lib/feed.js";
import { navigate } from "../lib/router.js";
import BundleCard from "../components/BundleCard.jsx";

export default function BundlesPage({ index, route }) {
  const bundles = index.bundles || [];
  const pluginsByNamespace = useMemo(
    () => new Map(index.plugins.map((plugin) => [plugin.namespace, plugin])),
    [index.plugins]
  );
  const activeQuery = (route.params.get("q") || "").trim();
  const [keyword, setKeyword] = useState(activeQuery);

  useEffect(() => {
    setKeyword(activeQuery);
  }, [activeQuery]);

  const filtered = useMemo(() => {
    const query = activeQuery.toLowerCase();
    if (!query) return bundles;
    return bundles.filter((bundle) =>
      buildBundleSearchText(bundle, pluginsByNamespace).includes(query)
    );
  }, [bundles, pluginsByNamespace, activeQuery]);

  const handleSearch = (event) => {
    event.preventDefault();
    const trimmed = keyword.trim();
    navigate(trimmed ? `#/bundles?q=${encodeURIComponent(trimmed)}` : "#/bundles");
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1>组合包</h1>
          <p>共收录 {bundles.length} 个组合包，整理了可以搭配使用的插件集合。</p>
        </div>
      </div>

      <div className="bundles-layout">
        <div className="results-top-panel bundle-search-panel">
          <div className="results-toolbar">
            <form className="results-search-form" role="search" onSubmit={handleSearch}>
              <div className="search-control">
                <svg
                  className="search-control-icon"
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                  focusable="false"
                >
                  <circle cx="11" cy="11" r="7" />
                  <line x1="16.65" y1="16.65" x2="21" y2="21" />
                </svg>
                <input
                  className="search-control-input"
                  type="search"
                  value={keyword}
                  onChange={(event) => setKeyword(event.target.value)}
                  placeholder="搜索组合包名称、简介、标签或插件…"
                  aria-label="搜索组合包"
                />
                <button type="submit" className="results-search-btn">
                  搜索
                </button>
              </div>
            </form>
          </div>
          <p className="result-count">
            共 {bundles.length} 个组合包，当前匹配 {filtered.length} 个
          </p>
          {activeQuery ? (
            <div className="active-filters">
              <button
                type="button"
                className="filter-chip"
                title="移除搜索关键词"
                onClick={() => navigate("#/bundles")}
              >
                关键词: {activeQuery} ×
              </button>
            </div>
          ) : null}
        </div>

        {bundles.length === 0 ? (
          <div className="state-box">
            <h2>暂无组合包</h2>
            <p>组合包由社区与维护者整理，欢迎通过 Pull Request 提交插件组合。</p>
          </div>
        ) : filtered.length === 0 ? (
          <div className="state-box">
            <h2>没有匹配的组合包</h2>
            <p>尝试更换搜索关键词，或查看全部组合包。</p>
            <button type="button" className="btn" onClick={() => navigate("#/bundles")}>
              查看全部组合包
            </button>
          </div>
        ) : (
          <div className="bundle-grid">
            {filtered.map((bundle) => (
              <BundleCard
                key={bundle.bundle_id}
                bundle={bundle}
                pluginsByNamespace={pluginsByNamespace}
              />
            ))}
          </div>
        )}
      </div>
    </>
  );
}
