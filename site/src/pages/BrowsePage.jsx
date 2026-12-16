import { useEffect, useMemo, useState } from "react";
import {
  CATEGORIES,
  CATEGORY_LABELS,
  DEFAULT_PAGE_SIZE,
  SORT_OPTIONS,
  STATUSES,
  STATUS_LABELS,
  TRUST_LABELS,
  TRUST_TIERS,
  collectTagFacets,
  filterPlugins,
  paginate,
  sortPlugins,
} from "../lib/feed.js";
import { commitFilters, hashForFilters, navigate, parseListFilters } from "../lib/router.js";
import PluginCard from "../components/PluginCard.jsx";
import Dropdown from "../components/Dropdown.jsx";

function FilterList({ title, options, selected, onToggle, query }) {
  const [collapsed, setCollapsed] = useState(false);
  const keyword = query.trim().toLowerCase();
  const titleMatches = keyword && title.toLowerCase().includes(keyword);
  const visibleOptions =
    keyword && !titleMatches
      ? options.filter((option) => String(option.label).toLowerCase().includes(keyword))
      : options;
  if (!visibleOptions.length) return null;
  const effectiveCollapsed = collapsed && !keyword;

  return (
    <div className="filter-group">
      <button
        type="button"
        className="filter-group-toggle"
        aria-expanded={!effectiveCollapsed}
        onClick={() => setCollapsed((value) => !value)}
      >
        <span>{title}</span>
        <svg
          className={`filter-chevron${effectiveCollapsed ? " is-collapsed" : ""}`}
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
          focusable="false"
        >
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </button>
      {effectiveCollapsed ? null : (
        <div className="filter-list">
          {visibleOptions.map((option) => {
            const active = selected.includes(option.id);
            const locked = Boolean(option.lockLast && active && selected.length === 1);
            return (
              <button
                key={option.id}
                type="button"
                className={`filter-row${active ? " is-active" : ""}`}
                aria-pressed={active}
                aria-disabled={locked || undefined}
                onClick={() => {
                  if (locked) return;
                  onToggle(option.id, !active);
                }}
              >
                <span className="filter-row-label">{option.label}</span>
                {option.count !== undefined ? (
                  <span className="filter-row-count">{option.count}</span>
                ) : null}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function BrowsePage({ index, route }) {
  const plugins = index.plugins;
  const filters = useMemo(() => parseListFilters(route.params), [route]);
  const [keyword, setKeyword] = useState(filters.q);
  const [filterQuery, setFilterQuery] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);

  useEffect(() => {
    setKeyword(filters.q);
  }, [filters.q]);

  const categoryCounts = useMemo(() => {
    const counts = new Map();
    for (const plugin of plugins) {
      counts.set(plugin.category, (counts.get(plugin.category) || 0) + 1);
    }
    return counts;
  }, [plugins]);

  const tierCounts = useMemo(() => {
    const counts = new Map();
    for (const plugin of plugins) {
      counts.set(plugin.trust_tier, (counts.get(plugin.trust_tier) || 0) + 1);
    }
    return counts;
  }, [plugins]);

  const statusCounts = useMemo(() => {
    const counts = new Map();
    for (const plugin of plugins) {
      counts.set(plugin.status, (counts.get(plugin.status) || 0) + 1);
    }
    return counts;
  }, [plugins]);

  const tagFacets = useMemo(() => collectTagFacets(plugins, 20), [plugins]);

  const filtered = useMemo(
    () => filterPlugins(plugins, filters),
    [plugins, filters]
  );
  const sorted = useMemo(
    () => sortPlugins(filtered, filters.sort),
    [filtered, filters.sort]
  );
  const paged = useMemo(
    () => paginate(sorted, filters.page, DEFAULT_PAGE_SIZE),
    [sorted, filters.page]
  );

  const categoryOptions = CATEGORIES.map((category) => ({
    id: category.id,
    label: category.label,
    count: categoryCounts.get(category.id) || 0,
  }));
  const tierOptions = TRUST_TIERS.map((tier) => ({
    id: tier.id,
    label: tier.label,
    count: tierCounts.get(tier.id) || 0,
  }));
  const statusOptions = STATUSES.map((status) => ({
    id: status.id,
    label: status.label,
    count: statusCounts.get(status.id) || 0,
    lockLast: true,
  }));
  const tagOptions = tagFacets.map((facet) => ({
    id: facet.tag,
    label: facet.tag,
    count: facet.count,
  }));
  const filterQueryNormalized = filterQuery.trim().toLowerCase();
  const filterGroups = [
    { title: "分类", options: categoryOptions },
    { title: "信任等级", options: tierOptions },
    { title: "状态", options: statusOptions },
    ...(tagOptions.length ? [{ title: "标签", options: tagOptions }] : []),
  ];
  const hasVisibleFilterGroup =
    !filterQueryNormalized ||
    filterGroups.some(
      (group) =>
        group.title.toLowerCase().includes(filterQueryNormalized) ||
        group.options.some((option) =>
          String(option.label).toLowerCase().includes(filterQueryNormalized)
        )
    );

  const handleSearchChange = (event) => {
    setKeyword(event.target.value);
  };

  const handleSearchSubmit = (event) => {
    event.preventDefault();
    commitFilters(
      (next) => {
        next.q = keyword.trim();
        next.page = 1;
      },
      { replace: false }
    );
  };

  const toggleArrayValue = (field, id, checked) => {
    commitFilters(
      (next) => {
        if (checked) next[field] = [...new Set([...next[field], id])];
        else next[field] = next[field].filter((item) => item !== id);
        next.page = 1;
      },
      { replace: false }
    );
  };

  const removeChip = (mutator) => {
    const next = {
      q: filters.q,
      categories: [...filters.categories],
      tiers: [...filters.tiers],
      statuses: [...filters.statuses],
      tags: [...filters.tags],
      sort: filters.sort,
      page: 1,
    };
    mutator(next);
    if (!next.statuses.length) next.statuses = ["active"];
    navigate(hashForFilters(next));
  };

  const chips = [];
  if (filters.q.trim()) {
    chips.push(
      <button
        key="q"
        type="button"
        className="filter-chip"
        title="移除关键词"
        onClick={() => removeChip((next) => (next.q = ""))}
      >
        关键词: {filters.q.trim()} ×
      </button>
    );
  }
  for (const category of filters.categories) {
    chips.push(
      <button
        key={`cat-${category}`}
        type="button"
        className="filter-chip"
        title="移除此分类"
        onClick={() =>
          removeChip((next) => {
            next.categories = next.categories.filter((item) => item !== category);
          })
        }
      >
        分类: {CATEGORY_LABELS[category]} ×
      </button>
    );
  }
  for (const tier of filters.tiers) {
    chips.push(
      <button
        key={`tier-${tier}`}
        type="button"
        className="filter-chip"
        title="移除此信任等级"
        onClick={() =>
          removeChip((next) => {
            next.tiers = next.tiers.filter((item) => item !== tier);
          })
        }
      >
        信任: {TRUST_LABELS[tier]} ×
      </button>
    );
  }
  const isDefaultStatus = filters.statuses.length === 1 && filters.statuses[0] === "active";
  if (!isDefaultStatus) {
    for (const status of filters.statuses) {
      chips.push(
        <button
          key={`status-${status}`}
          type="button"
          className="filter-chip"
          title="移除此状态"
          onClick={() =>
            removeChip((next) => {
              next.statuses = next.statuses.filter((item) => item !== status);
            })
          }
        >
          状态: {STATUS_LABELS[status] || status} ×
        </button>
      );
    }
  }
  for (const tag of filters.tags) {
    chips.push(
      <button
        key={`tag-${tag}`}
        type="button"
        className="filter-chip"
        title="移除此标签"
        onClick={() =>
          removeChip((next) => {
            next.tags = next.tags.filter((item) => item !== tag);
          })
        }
      >
        标签: {tag} ×
      </button>
    );
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>插件列表</h1>
          <p>共收录 {plugins.length} 个插件，可按关键词、分类、信任等级与状态筛选。</p>
        </div>
        <button
          type="button"
          className="btn btn-sm mobile-filter-toggle"
          aria-expanded={filtersOpen}
          onClick={() => setFiltersOpen((open) => !open)}
        >
          筛选
        </button>
      </div>

      <div className={`browse-layout${filtersOpen ? " filters-open" : ""}`}>
        <aside className="filters" aria-label="筛选条件">
          <div className="filters-search-row">
            <div className="filters-search-wrap">
              <svg
                className="filters-search-icon"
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
                className="filters-search-input"
                type="search"
                value={filterQuery}
                onChange={(event) => setFilterQuery(event.target.value)}
                placeholder="搜索筛选条件…"
                aria-label="搜索筛选条件"
              />
            </div>
            <button
              type="button"
              className="filters-icon-btn"
              onClick={() => {
                setFilterQuery("");
                navigate("#/plugins");
              }}
              aria-label="重置筛选"
              title="重置筛选"
            >
              <svg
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
                <path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z" />
                <circle cx="12" cy="12" r="3" />
              </svg>
            </button>
          </div>

          {!hasVisibleFilterGroup ? (
            <p className="filters-empty">没有匹配的筛选条件</p>
          ) : null}

          <FilterList
            title="分类"
            options={categoryOptions}
            selected={filters.categories}
            query={filterQuery}
            onToggle={(id, checked) => toggleArrayValue("categories", id, checked)}
          />

          <FilterList
            title="信任等级"
            options={tierOptions}
            selected={filters.tiers}
            query={filterQuery}
            onToggle={(id, checked) => toggleArrayValue("tiers", id, checked)}
          />

          <FilterList
            title="状态"
            options={statusOptions}
            selected={filters.statuses}
            query={filterQuery}
            onToggle={(id, checked) =>
              commitFilters(
                (next) => {
                  if (checked) next.statuses = [...new Set([...next.statuses, id])];
                  else next.statuses = next.statuses.filter((item) => item !== id);
                  next.page = 1;
                },
                { replace: false }
              )
            }
          />

          {tagOptions.length ? (
            <FilterList
              title="标签"
              options={tagOptions}
              selected={filters.tags}
              query={filterQuery}
              onToggle={(id, checked) => toggleArrayValue("tags", id, checked)}
            />
          ) : null}
        </aside>

        <section className="results" aria-label="插件检索结果">
          <div className="results-top-panel">
            <div className="results-toolbar">
              <form className="results-search-form" role="search" onSubmit={handleSearchSubmit}>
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
                    onChange={handleSearchChange}
                    placeholder="在当前筛选内搜索插件…"
                    aria-label="搜索插件"
                  />
                  <button type="submit" className="results-search-btn">
                    搜索
                  </button>
                </div>
              </form>
              <div className="results-tools">
                <label htmlFor="plugin-sort">排序</label>
                <Dropdown
                  id="plugin-sort"
                  ariaLabel="排序方式"
                  value={filters.sort}
                  options={SORT_OPTIONS}
                  onChange={(value) => {
                    commitFilters(
                      (next) => {
                        next.sort = value;
                        next.page = 1;
                      },
                      { replace: false }
                    );
                  }}
                />
              </div>
            </div>

            <p className="result-count" aria-live="polite">
              共 {plugins.length} 个插件，当前匹配 {filtered.length} 个
            </p>

            <div className="active-filters">{chips}</div>
          </div>

          {paged.items.length ? (
            <div className="plugin-grid">
              {paged.items.map((plugin) => (
                <PluginCard key={plugin.namespace} plugin={plugin} />
              ))}
            </div>
          ) : (
            <div className="state-box">
              <h2>未找到匹配的插件</h2>
              <p>请尝试调整搜索关键词或筛选条件。</p>
              <button type="button" className="btn" onClick={() => navigate("#/plugins")}>
                清除筛选
              </button>
            </div>
          )}

          <div className="pagination">
            {paged.totalPages > 1 ? (
              <button
                type="button"
                className="btn btn-sm"
                disabled={paged.page <= 1}
                onClick={() =>
                  commitFilters(
                    (next) => {
                      next.page = Math.max(1, paged.page - 1);
                    },
                    { replace: false }
                  )
                }
              >
                ← 上一页
              </button>
            ) : null}
            <span>
              第 {paged.page} / {paged.totalPages} 页
            </span>
            {paged.totalPages > 1 ? (
              <button
                type="button"
                className="btn btn-sm"
                disabled={paged.page >= paged.totalPages}
                onClick={() =>
                  commitFilters(
                    (next) => {
                      next.page = Math.min(paged.totalPages, paged.page + 1);
                    },
                    { replace: false }
                  )
                }
              >
                下一页 →
              </button>
            ) : null}
          </div>
        </section>
      </div>
    </>
  );
}
