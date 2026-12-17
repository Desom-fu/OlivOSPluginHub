import { CATEGORY_LABELS, SORT_OPTIONS, STATUS_LABELS, TRUST_LABELS } from "./feed.js";

const VALID_SORTS = new Set(SORT_OPTIONS.map((item) => item.id));

export function currentHash() {
  return window.location.hash || "#/";
}

export function parseRouteFromHash(hash) {
  const raw = (hash || "#/").replace(/^#/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const path = pathPart.startsWith("/") ? pathPart : `/${pathPart}`;
  const params = new URLSearchParams(queryPart);
  if (path === "/" || path === "") return { name: "home", params };
  if (path === "/plugins") return { name: "plugins", params };
  if (path === "/bundles") return { name: "bundles", params };
  if (path === "/about") return { name: "about", params };
  if (path.startsWith("/bundle/")) {
    let bundleId = "";
    try {
      bundleId = decodeURIComponent(path.slice("/bundle/".length));
    } catch (_error) {
      bundleId = path.slice("/bundle/".length);
    }
    return { name: "bundle", bundleId, params };
  }
  if (path.startsWith("/plugin/")) {
    let namespace = "";
    try {
      namespace = decodeURIComponent(path.slice("/plugin/".length));
    } catch (_error) {
      namespace = path.slice("/plugin/".length);
    }
    return { name: "plugin", ns: namespace, params };
  }
  return { name: "notfound", params };
}

export function navigate(hash, { replace = false } = {}) {
  const target = hash || "#/";
  if (replace) {
    if ((window.location.hash || "#/") !== target) {
      window.history.replaceState(null, "", target);
    }
    window.dispatchEvent(new Event("app:hashchange"));
  } else if ((window.location.hash || "#/") === target) {
    window.dispatchEvent(new Event("app:hashchange"));
  } else {
    window.location.hash = target;
  }
}

function splitCsv(value) {
  return (value || "")
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

export function parseListFilters(params) {
  const categories = splitCsv(params.get("category")).filter((value) =>
    Object.prototype.hasOwnProperty.call(CATEGORY_LABELS, value)
  );
  const tiers = splitCsv(params.get("tier")).filter((value) =>
    Object.prototype.hasOwnProperty.call(TRUST_LABELS, value)
  );
  let statuses = splitCsv(params.get("status")).filter((value) =>
    Object.prototype.hasOwnProperty.call(STATUS_LABELS, value)
  );
  if (!params.has("status") || statuses.length === 0) statuses = ["active"];
  const tags = splitCsv(params.get("tag"));
  const q = params.get("q") || "";
  let sort = params.get("sort") || "default";
  if (!VALID_SORTS.has(sort)) sort = "default";
  const parsedPage = parseInt(params.get("page") || "1", 10);
  const page = Number.isFinite(parsedPage) && parsedPage > 0 ? parsedPage : 1;
  return { q, categories, tiers, statuses, tags, sort, page };
}

export function hashForFilters(filters) {
  const params = new URLSearchParams();
  const keyword = (filters.q || "").trim();
  if (keyword) params.set("q", keyword);
  if (filters.categories.length) params.set("category", filters.categories.join(","));
  if (filters.tiers.length) params.set("tier", filters.tiers.join(","));
  if (!(filters.statuses.length === 1 && filters.statuses[0] === "active")) {
    params.set("status", filters.statuses.join(","));
  }
  if (filters.tags.length) params.set("tag", filters.tags.join(","));
  if (filters.sort && filters.sort !== "default") params.set("sort", filters.sort);
  if (filters.page > 1) params.set("page", String(filters.page));
  const query = params.toString();
  return `#/plugins${query ? `?${query}` : ""}`;
}

export function commitFilters(mutator, { replace = false } = {}) {
  const current = parseListFilters(parseRouteFromHash(currentHash()).params);
  const next = {
    q: current.q,
    categories: [...current.categories],
    tiers: [...current.tiers],
    statuses: [...current.statuses],
    tags: [...current.tags],
    sort: current.sort,
    page: current.page,
  };
  mutator(next);
  if (!Array.isArray(next.statuses) || next.statuses.length === 0) next.statuses = ["active"];
  next.page = Math.max(1, Math.floor(Number(next.page) || 1));
  navigate(hashForFilters(next), { replace });
}
