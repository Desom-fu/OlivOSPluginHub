/**
 * 插件市场前端数据层：同源 API 请求、数据规范化与纯函数过滤/排序/分页工具。
 * 接口地址使用相对路径，确保线上（https://plugin.olivos.run/）与本地预览行为一致。
 */

export const FEED_BASE = "api/v1/feed/";
export const DEFAULT_PAGE_SIZE = 24;

export const CATEGORIES = [
  { id: "core", label: "核心组件" },
  { id: "trpg", label: "跑团与规则" },
  { id: "utility", label: "实用工具" },
  { id: "entertainment", label: "娱乐互动" },
  { id: "admin", label: "群管与运维" },
  { id: "adapter", label: "平台扩展" },
  { id: "protocol", label: "协议供应" },
  { id: "webui", label: "界面增强" },
  { id: "other", label: "其他" },
];

export const CATEGORY_LABELS = Object.fromEntries(CATEGORIES.map((item) => [item.id, item.label]));

const CATEGORY_TAG_VALUES = new Map(
  CATEGORIES.flatMap((item) => [
    [item.id, item.id],
    [item.label, item.id],
  ])
);

export function isCategoryTag(tag) {
  return CATEGORY_TAG_VALUES.has(tag);
}

export function resolvePluginCategories(category, tags = []) {
  const result = [];
  const add = (id) => {
    if (id && !result.includes(id)) result.push(id);
  };
  add(category);
  for (const tag of tags) {
    const id = CATEGORY_TAG_VALUES.get(tag);
    if (id) add(id);
  }
  return result;
}

export const TAG_LABELS = {
  olivadice: "OlivaDice",
  olivos: "OlivOS",
  official: "官方",
  ai: "AI",
  dice: "Dice",
};

export function formatTagLabel(tag) {
  return Object.prototype.hasOwnProperty.call(TAG_LABELS, tag) ? TAG_LABELS[tag] : tag;
}

export const TRUST_TIERS = [
  { id: "official", label: "官方" },
  { id: "verified", label: "认证" },
  { id: "community", label: "社区" },
];

export const TRUST_LABELS = Object.fromEntries(TRUST_TIERS.map((item) => [item.id, item.label]));

export const STATUSES = [
  { id: "active", label: "正常上架" },
  { id: "deprecated", label: "已弃用" },
  { id: "unlisted", label: "未列出" },
  { id: "blocked", label: "安全下架" },
];

export const STATUS_LABELS = Object.fromEntries(STATUSES.map((item) => [item.id, item.label]));

export const SORT_OPTIONS = [
  { id: "default", label: "默认排序" },
  { id: "name", label: "按名称" },
  { id: "published_at", label: "按发布时间" },
  { id: "trust", label: "按信任等级" },
];

const TRUST_RANK = { official: 0, verified: 1, community: 2 };

function str(value) {
  return typeof value === "string" ? value : "";
}

export function safeUrl(value) {
  return typeof value === "string" && /^https:\/\//i.test(value) ? value : "";
}

function num(value, fallback = null) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function normalizeAsset(raw) {
  const asset = raw && typeof raw === "object" ? raw : {};
  const direct = Array.isArray(asset.direct_urls) ? asset.direct_urls.map(safeUrl).filter(Boolean) : [];
  return {
    filename: str(asset.filename),
    size: num(asset.size, 0),
    sha256: str(asset.sha256),
    origin_url: safeUrl(asset.origin_url),
    direct_urls: direct,
    allow_proxy_rewrite: Boolean(asset.allow_proxy_rewrite),
  };
}

function normalizeDependencies(raw) {
  const deps = raw && typeof raw === "object" ? raw : {};
  const pluginList = (items) =>
    Array.isArray(items)
      ? items
          .filter((item) => item && typeof item === "object" && typeof item.namespace === "string")
          .map((item) => ({
            namespace: item.namespace,
            min_svn: num(item.min_svn, null),
            min_version: str(item.min_version),
            max_svn: num(item.max_svn, null),
            reason: str(item.reason),
          }))
      : [];
  const conflicts = Array.isArray(deps.conflicts)
    ? deps.conflicts
        .filter((item) => item && typeof item === "object" && typeof item.namespace === "string")
        .map((item) => ({ namespace: item.namespace, reason: str(item.reason) }))
    : [];
  const python = Array.isArray(deps.python)
    ? deps.python
        .filter((item) => item && typeof item === "object" && typeof item.package === "string")
        .map((item) => ({
          package: item.package,
          import_name: str(item.import_name) || item.package,
          specifier: str(item.specifier),
          optional: Boolean(item.optional),
          builtin_expected: Boolean(item.builtin_expected),
          reason: str(item.reason),
        }))
    : [];
  return {
    plugins: pluginList(deps.plugins),
    optional_plugins: pluginList(deps.optional_plugins),
    conflicts,
    python,
  };
}

function normalizeFeatures(raw) {
  const f = raw && typeof raw === "object" ? raw : {};
  return {
    has_webui: Boolean(f.has_webui),
    has_menu: Boolean(f.has_menu),
    has_schedule: Boolean(f.has_schedule),
  };
}

function normalizeLatest(raw) {
  const latest = raw && typeof raw === "object" ? raw : {};
  const auditRaw = latest.audit && typeof latest.audit === "object" ? latest.audit : {};
  const binaryFiles = Array.isArray(auditRaw.binary_files)
    ? auditRaw.binary_files.filter((item) => typeof item === "string")
    : [];
  return {
    channel: latest.channel === "beta" ? "beta" : "stable",
    version: str(latest.version),
    svn: num(latest.svn, null),
    tag: str(latest.tag),
    published_at: str(latest.published_at),
    compatible_svn: num(latest.compatible_svn, null),
    min_olivos_svn: num(latest.min_olivos_svn, null),
    min_olivos_version: str(latest.min_olivos_version),
    max_olivos_svn: num(latest.max_olivos_svn, null),
    priority: num(latest.priority, 0),
    message_mode: str(latest.message_mode),
    support: Array.isArray(latest.support) ? latest.support : [],
    features: normalizeFeatures(latest.features),
    asset: normalizeAsset(latest.asset),
    dependencies: normalizeDependencies(latest.dependencies),
    audit: {
      has_binaries: Boolean(auditRaw.has_binaries || binaryFiles.length),
      binary_files: binaryFiles,
      checked_at: str(auditRaw.checked_at),
      ci_passed: Boolean(auditRaw.ci_passed),
    },
  };
}

function normalizeVersion(raw) {
  if (!raw || typeof raw !== "object") return null;
  return {
    channel: raw.channel === "beta" ? "beta" : "stable",
    version: str(raw.version),
    svn: num(raw.svn, null),
    tag: str(raw.tag),
    published_at: str(raw.published_at),
    compatible_svn: num(raw.compatible_svn, null),
    min_olivos_svn: num(raw.min_olivos_svn, null),
    max_olivos_svn: num(raw.max_olivos_svn, null),
    asset: normalizeAsset(raw.asset),
    changelog: str(raw.changelog),
  };
}

export function normalizePlugin(raw) {
  const source = raw && typeof raw === "object" ? raw : {};
  const linksRaw = source.links && typeof source.links === "object" ? source.links : {};
  const namespace = str(source.namespace);
  const category = str(source.category) || "other";
  const tags = Array.isArray(source.tags) ? source.tags.filter((tag) => typeof tag === "string") : [];
  return {
    namespace,
    name: str(source.name) || namespace,
    author: str(source.author),
    summary: str(source.summary),
    category,
    categories: resolvePluginCategories(category, tags),
    tags,
    license: str(source.license),
    trust_tier: Object.prototype.hasOwnProperty.call(TRUST_LABELS, source.trust_tier)
      ? source.trust_tier
      : "community",
    status: Object.prototype.hasOwnProperty.call(STATUS_LABELS, source.status)
      ? source.status
      : "active",
    status_reason: str(source.status_reason),
    icon_url: safeUrl(source.icon_url),
    links: {
      homepage: safeUrl(linksRaw.homepage),
      repository: safeUrl(linksRaw.repository),
      docs: safeUrl(linksRaw.docs),
      issues: safeUrl(linksRaw.issues),
      forum: safeUrl(linksRaw.forum),
    },
    detail_url: safeUrl(source.detail_url),
    latest: normalizeLatest(source.latest),
    versions: Array.isArray(source.versions)
      ? source.versions.map(normalizeVersion).filter(Boolean)
      : [],
  };
}

function normalizeMaintainer(raw) {
  if (!raw || typeof raw !== "object") return null;
  const name = str(raw.name);
  if (!name) return null;
  return {
    name,
    github: str(raw.github),
    url: safeUrl(raw.url),
  };
}

export function normalizeBundlePluginRef(raw) {
  if (typeof raw === "string") {
    return raw ? { namespace: raw, note: "", optional: false } : null;
  }
  if (raw && typeof raw === "object") {
    const namespace = str(raw.namespace);
    if (!namespace) return null;
    return {
      namespace,
      note: str(raw.note),
      optional: Boolean(raw.optional),
    };
  }
  return null;
}

export function normalizeBundle(raw) {
  const source = raw && typeof raw === "object" ? raw : {};
  const linksRaw = source.links && typeof source.links === "object" ? source.links : {};
  const plugins = Array.isArray(source.plugins)
    ? source.plugins.map(normalizeBundlePluginRef).filter(Boolean)
    : [];
  return {
    bundle_id: str(source.bundle_id),
    name: str(source.name) || str(source.bundle_id),
    summary: str(source.summary),
    description: str(source.description),
    tags: Array.isArray(source.tags)
      ? source.tags.filter((tag) => typeof tag === "string")
      : [],
    maintainers: Array.isArray(source.maintainers)
      ? source.maintainers.map(normalizeMaintainer).filter(Boolean)
      : [],
    links: {
      homepage: safeUrl(linksRaw.homepage),
      repository: safeUrl(linksRaw.repository),
      docs: safeUrl(linksRaw.docs),
    },
    plugins,
    detail_url: safeUrl(source.detail_url),
    generated_at: str(source.generated_at),
  };
}

function normalizeIndex(raw) {
  if (!raw || typeof raw !== "object") throw new Error("索引数据格式不符合预期");
  if (raw.schema_version !== 1) throw new Error("不支持的索引协议版本");
  if (!Array.isArray(raw.plugins)) throw new Error("索引缺少 plugins 数组");
  return {
    schema_version: 1,
    source_id: str(raw.source_id),
    name: str(raw.name) || "OlivOS 插件市场",
    description: str(raw.description),
    maintainer: str(raw.maintainer),
    homepage: safeUrl(raw.homepage),
    generated_at: str(raw.generated_at),
    ttl_seconds: num(raw.ttl_seconds, 3600),
    mirrors_url: safeUrl(raw.mirrors_url),
    plugins: raw.plugins
      .filter((item) => item && typeof item === "object" && typeof item.namespace === "string")
      .map(normalizePlugin),
    bundles: Array.isArray(raw.bundles)
      ? raw.bundles
          .map(normalizeBundle)
          .filter((bundle) => bundle.bundle_id)
      : [],
  };
}

async function fetchJsonText(url, { timeoutMs = 10000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, { cache: "no-store", signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const text = await response.text();
    try {
      return JSON.parse(text);
    } catch (_error) {
      throw new Error("接口返回的不是合法 JSON");
    }
  } catch (error) {
    if (error && error.name === "AbortError") throw new Error("请求超时");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

export async function fetchIndex(options = {}) {
  const data = await fetchJsonText(FEED_BASE, options);
  return normalizeIndex(data);
}

export async function fetchDetail(namespace, options = {}) {
  const url = `${FEED_BASE}plugins/${encodeURIComponent(namespace)}.json`;
  const data = await fetchJsonText(url, options);
  if (!data || typeof data !== "object") throw new Error("详情数据格式不符合预期");
  return data;
}

export async function fetchBundleDetail(bundleId, options = {}) {
  const url = `${FEED_BASE}bundles/${encodeURIComponent(bundleId)}.json`;
  const data = await fetchJsonText(url, options);
  if (!data || typeof data !== "object") throw new Error("组合包详情数据格式不符合预期");
  return normalizeBundle(data);
}

export function resolveBundleMembers(bundle, pluginsByNamespace = new Map()) {
  return (bundle.plugins || []).map((ref) => ({
    ...ref,
    plugin: pluginsByNamespace.get(ref.namespace) || null,
  }));
}

export function buildBundleSearchText(bundle, pluginsByNamespace = new Map()) {
  const memberText = (bundle.plugins || []).flatMap((ref) => {
    const plugin = pluginsByNamespace.get(ref.namespace);
    return [
      ref.namespace,
      ref.note,
      plugin ? plugin.name : "",
      plugin ? plugin.summary : "",
    ];
  });
  return [
    bundle.bundle_id,
    bundle.name,
    bundle.summary,
    bundle.description,
    ...(bundle.tags || []).flatMap((tag) => [tag, formatTagLabel(tag)]),
    ...memberText,
  ]
    .join(" ")
    .toLowerCase();
}

export function buildSearchText(plugin) {
  const categories =
    Array.isArray(plugin.categories) && plugin.categories.length
      ? plugin.categories
      : [plugin.category];
  return [
    plugin.name,
    plugin.namespace,
    plugin.author,
    plugin.summary,
    ...categories.flatMap((category) => [category, CATEGORY_LABELS[category] || ""]),
    ...plugin.tags.flatMap((tag) => [tag, formatTagLabel(tag)]),
  ]
    .join(" ")
    .toLowerCase();
}

export function filterPlugins(plugins, filters = {}) {
  const keyword = (filters.q || "").trim().toLowerCase();
  const categories = Array.isArray(filters.categories) ? filters.categories : [];
  const tiers = Array.isArray(filters.tiers) ? filters.tiers : [];
  const statuses =
    Array.isArray(filters.statuses) && filters.statuses.length ? filters.statuses : ["active"];
  const tags = Array.isArray(filters.tags) ? filters.tags : [];

  return plugins.filter((plugin) => {
    if (!statuses.includes(plugin.status)) return false;
    const pluginCategories =
      Array.isArray(plugin.categories) && plugin.categories.length
        ? plugin.categories
        : [plugin.category];
    if (categories.length && !pluginCategories.some((category) => categories.includes(category))) {
      return false;
    }
    if (tiers.length && !tiers.includes(plugin.trust_tier)) return false;
    if (tags.length && !tags.every((tag) => plugin.tags.includes(tag))) return false;
    if (keyword && !buildSearchText(plugin).includes(keyword)) return false;
    return true;
  });
}

export function sortPlugins(plugins, sortKey = "default") {
  const list = [...plugins];
  if (sortKey === "name") {
    return list.sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));
  }
  if (sortKey === "published_at") {
    return list.sort((a, b) =>
      String(b.latest.published_at || "").localeCompare(String(a.latest.published_at || ""))
    );
  }
  if (sortKey === "trust") {
    return list.sort(
      (a, b) =>
        TRUST_RANK[a.trust_tier] - TRUST_RANK[b.trust_tier] ||
        a.name.localeCompare(b.name, "zh-CN")
    );
  }
  return list;
}

export function paginate(items, page, pageSize = DEFAULT_PAGE_SIZE) {
  const size = pageSize > 0 ? pageSize : DEFAULT_PAGE_SIZE;
  const totalItems = items.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / size));
  const rawPage = Number.isFinite(Number(page)) ? Math.floor(Number(page)) : 1;
  const current = Math.min(Math.max(1, rawPage), totalPages);
  const start = (current - 1) * size;
  return {
    items: items.slice(start, start + size),
    page: current,
    totalPages,
    totalItems,
  };
}

export function collectTagFacets(plugins, limit = 20) {
  const counts = new Map();
  for (const plugin of plugins) {
    for (const tag of plugin.tags) {
      if (isCategoryTag(tag)) continue;
      counts.set(tag, (counts.get(tag) || 0) + 1);
    }
  }
  return [...counts.entries()]
    .map(([tag, count]) => ({ tag, count }))
    .sort((a, b) => b.count - a.count || a.tag.localeCompare(b.tag, "zh-CN"))
    .slice(0, limit);
}

export function formatDate(value) {
  if (typeof value !== "string" || !value) return "未知";
  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[1]}-${match[2]}-${match[3]}` : value;
}

export function formatDateTime(value) {
  if (typeof value !== "string" || !value) return "未知";
  return value.replace("T", " ").replace(/\.\d+Z$/, "Z").slice(0, 16);
}

export function formatBytes(bytes) {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) return "未知";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MiB`;
}

export function shortHash(value) {
  if (typeof value !== "string" || value.length <= 20) return value || "—";
  return `${value.slice(0, 12)}…${value.slice(-6)}`;
}
