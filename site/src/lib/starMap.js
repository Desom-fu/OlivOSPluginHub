/**
 * 插件关系星图数据层：基于聚合索引中的插件依赖声明构建关系图，并提供确定性布局。
 * 纯函数模块，不依赖 React DOM，便于 Node 单元测试。
 */

export const ROLE_LABELS = {
  root: "当前插件",
  prerequisite: "前置插件",
  extension: "拓展插件",
  optional: "联动插件",
  conflict: "冲突插件",
};

export const EDGE_LABELS = {
  required: "前置依赖",
  optional: "可选联动",
  conflict: "冲突关系",
};

const ALLOWED_STATUSES = new Set(["active", "deprecated"]);

function depNamespaces(list) {
  if (!Array.isArray(list)) return [];
  const seen = new Set();
  const result = [];
  for (const item of list) {
    const namespace =
      typeof item === "string"
        ? item
        : item && typeof item === "object" && typeof item.namespace === "string"
          ? item.namespace
          : "";
    if (namespace && !seen.has(namespace)) {
      seen.add(namespace);
      result.push(namespace);
    }
  }
  return result;
}

function addEdge(map, from, to) {
  if (!from || !to || from === to) return;
  if (!map.has(from)) map.set(from, new Set());
  map.get(from).add(to);
}

function sortedValues(map, key) {
  const set = map.get(key);
  return set ? [...set].sort() : [];
}

function dependenciesOf(plugin) {
  const deps = plugin && plugin.latest && plugin.latest.dependencies;
  const safe = deps && typeof deps === "object" ? deps : {};
  return {
    required: depNamespaces(safe.plugins),
    optional: depNamespaces(safe.optional_plugins),
    conflicts: depNamespaces(safe.conflicts),
  };
}

/**
 * 构建以 rootNamespaces 为中心的关系图。
 * @returns {{
 *   roots: string[],
 *   nodes: Array<{id:string, namespace:string, name:string, role:string, distance:number, plugin:object}>,
 *   edges: Array<{id:string, source:string, target:string, type:string}>,
 *   totalCandidateCount: number,
 *   truncated: boolean,
 *   limit: number
 * }}
 */
export function buildRelationGraph(plugins, rootNamespaces, options = {}) {
  const pluginList = Array.isArray(plugins) ? plugins.filter((p) => p && typeof p.namespace === "string") : [];
  const byNs = new Map();
  for (const plugin of pluginList) {
    if (!byNs.has(plugin.namespace)) byNs.set(plugin.namespace, plugin);
  }

  const rawRoots = Array.isArray(rootNamespaces) ? rootNamespaces : [rootNamespaces];
  const roots = [];
  const rootSeen = new Set();
  for (const root of rawRoots) {
    if (typeof root === "string" && root && !rootSeen.has(root) && byNs.has(root)) {
      rootSeen.add(root);
      roots.push(root);
    }
  }

  const parsedLimit = Number(options.limit);
  const limit =
    Number.isFinite(parsedLimit) && parsedLimit >= 1 ? Math.floor(parsedLimit) : 50;

  if (!roots.length) {
    return {
      roots: [],
      nodes: [],
      edges: [],
      totalCandidateCount: 0,
      truncated: false,
      limit,
    };
  }

  const rootSet = new Set(roots);
  const allowed = (ns) => {
    if (rootSet.has(ns)) return true;
    const plugin = byNs.get(ns);
    if (!plugin) return false;
    const status = typeof plugin.status === "string" ? plugin.status : "active";
    return ALLOWED_STATUSES.has(status);
  };

  const requiredOut = new Map();
  const requiredIn = new Map();
  const optionalOut = new Map();
  const optionalIn = new Map();
  const conflictOut = new Map();
  const conflictIn = new Map();

  for (const plugin of pluginList) {
    const ns = plugin.namespace;
    if (!allowed(ns)) continue;
    const deps = dependenciesOf(plugin);
    for (const target of deps.required) {
      if (!allowed(target)) continue;
      addEdge(requiredOut, ns, target);
      addEdge(requiredIn, target, ns);
    }
    for (const target of deps.optional) {
      if (!allowed(target)) continue;
      addEdge(optionalOut, ns, target);
      addEdge(optionalIn, target, ns);
    }
    for (const target of deps.conflicts) {
      if (!allowed(target)) continue;
      addEdge(conflictOut, ns, target);
      addEdge(conflictIn, target, ns);
    }
  }

  // 前置：当前插件声明依赖的必需前置（可传递）
  const prerequisiteOrder = [];
  const prerequisiteDistance = new Map();
  const prerequisiteQueue = [];
  for (const root of roots) {
    prerequisiteDistance.set(root, 0);
    prerequisiteQueue.push(root);
  }
  for (let cursor = 0; cursor < prerequisiteQueue.length; cursor += 1) {
    const current = prerequisiteQueue[cursor];
    const nextDistance = prerequisiteDistance.get(current) + 1;
    for (const target of sortedValues(requiredOut, current)) {
      if (prerequisiteDistance.has(target)) continue;
      prerequisiteDistance.set(target, nextDistance);
      if (!rootSet.has(target)) prerequisiteOrder.push(target);
      prerequisiteQueue.push(target);
    }
  }

  // 拓展：直接或间接依赖当前插件的插件（required 反向闭包）
  const extensionOrder = [];
  const extensionDistance = new Map();
  const extensionQueue = [];
  for (const root of roots) {
    extensionDistance.set(root, 0);
    extensionQueue.push(root);
  }
  for (let cursor = 0; cursor < extensionQueue.length; cursor += 1) {
    const current = extensionQueue[cursor];
    const nextDistance = extensionDistance.get(current) + 1;
    for (const source of sortedValues(requiredIn, current)) {
      if (extensionDistance.has(source)) continue;
      extensionDistance.set(source, nextDistance);
      if (!rootSet.has(source)) extensionOrder.push(source);
      extensionQueue.push(source);
    }
  }

  // 前置模组往外 1 步：将前置插件的直接邻居（所有已声明关系，仅展开一层）纳入候选
  const prerequisiteNeighborDistance = new Map();
  for (const prereq of prerequisiteOrder) {
    const nextDistance = (prerequisiteDistance.get(prereq) ?? 0) + 1;
    for (const relationMap of [
      requiredOut,
      requiredIn,
      optionalOut,
      optionalIn,
      conflictOut,
      conflictIn,
    ]) {
      for (const neighbor of relationMap.get(prereq) || []) {
        if (rootSet.has(neighbor)) continue;
        const previous = prerequisiteNeighborDistance.get(neighbor);
        if (previous === undefined || nextDistance < previous) {
          prerequisiteNeighborDistance.set(neighbor, nextDistance);
        }
      }
    }
  }
  const prerequisiteNeighborOrder = [...prerequisiteNeighborDistance.entries()]
    .sort((a, b) => a[1] - b[1] || a[0].localeCompare(b[0]))
    .map(([ns]) => ns);

  // 联动 / 冲突：只取与根节点（当前插件或组合包成员）直接存在 optional / conflict 关系的插件
  const optionalConflictCandidates = new Set();
  for (const root of roots) {
    for (const target of [
      ...sortedValues(optionalOut, root),
      ...sortedValues(optionalIn, root),
      ...sortedValues(conflictOut, root),
      ...sortedValues(conflictIn, root),
    ]) {
      if (!rootSet.has(target)) optionalConflictCandidates.add(target);
    }
  }

  const order = [];
  const seen = new Set();
  const orderedCandidates = [
    ...roots,
    ...prerequisiteOrder,
    ...extensionOrder,
    ...[...optionalConflictCandidates].sort(),
    ...prerequisiteNeighborOrder,
  ];
  for (const ns of orderedCandidates) {
    if (!seen.has(ns)) {
      seen.add(ns);
      order.push(ns);
    }
  }

  const effectiveLimit = Math.max(limit, roots.length);
  const selected = order.slice(0, effectiveLimit);
  const selectedSet = new Set(selected);
  const prerequisiteSet = new Set(prerequisiteOrder.filter((ns) => selectedSet.has(ns)));
  const extensionSet = new Set(extensionOrder.filter((ns) => selectedSet.has(ns)));

  const conflictSet = new Set();
  for (const ns of selected) {
    const hasConflict =
      sortedValues(conflictOut, ns).some((t) => selectedSet.has(t)) ||
      sortedValues(conflictIn, ns).some((t) => selectedSet.has(t));
    if (hasConflict) conflictSet.add(ns);
  }

  const nodes = selected.map((ns) => {
    const plugin = byNs.get(ns);
    let role = "optional";
    if (rootSet.has(ns)) role = "root";
    else if (prerequisiteSet.has(ns)) role = "prerequisite";
    else if (extensionSet.has(ns)) role = "extension";
    else if (conflictSet.has(ns)) role = "conflict";
    return {
      id: ns,
      namespace: ns,
      name: plugin && typeof plugin.name === "string" && plugin.name ? plugin.name : ns,
      role,
      distance:
        rootSet.has(ns)
          ? 0
          : prerequisiteDistance.get(ns) ??
            extensionDistance.get(ns) ??
            prerequisiteNeighborDistance.get(ns) ??
            1,
      plugin,
    };
  });

  const edges = [];
  const requiredPairKeys = new Set();
  const conflictPairKeys = new Set();
  const optionalByPair = new Map();

  for (const source of selected) {
    for (const target of sortedValues(requiredOut, source)) {
      if (!selectedSet.has(target) || source === target) continue;
      const key = `required:${source}>${target}`;
      if (requiredPairKeys.has(key)) continue;
      requiredPairKeys.add(key);
      edges.push({ id: key, source, target, type: "required" });
    }
  }
  for (const source of selected) {
    for (const target of sortedValues(conflictOut, source)) {
      if (!selectedSet.has(target) || source === target) continue;
      const pair = [source, target].sort();
      const key = `${pair[0]}|${pair[1]}`;
      if (conflictPairKeys.has(key)) continue;
      conflictPairKeys.add(key);
      edges.push({ id: `conflict:${key}`, source, target, type: "conflict" });
    }
  }
  for (const source of selected) {
    for (const target of sortedValues(optionalOut, source)) {
      if (!selectedSet.has(target) || source === target) continue;
      const pair = [source, target].sort();
      const key = `${pair[0]}|${pair[1]}`;
      if (conflictPairKeys.has(key)) continue;
      if (
        requiredPairKeys.has(`required:${pair[0]}>${pair[1]}`) ||
        requiredPairKeys.has(`required:${pair[1]}>${pair[0]}`)
      ) {
        continue;
      }
      let record = optionalByPair.get(key);
      if (!record) {
        record = { source: null, target: null, directions: new Set() };
        optionalByPair.set(key, record);
      }
      const directionKey = `${source}>${target}`;
      if (!record.directions.has(directionKey)) {
        record.directions.add(directionKey);
        if (!record.source) {
          record.source = source;
          record.target = target;
        }
      }
    }
  }
  for (const [key, record] of optionalByPair) {
    const [left, right] = key.split("|");
    const mutual =
      record.directions.has(`${left}>${right}`) &&
      record.directions.has(`${right}>${left}`);
    edges.push({
      id: `optional:${key}`,
      source: mutual ? left : record.source,
      target: mutual ? right : record.target,
      type: "optional",
      mutual,
    });
  }

  return {
    roots,
    nodes,
    edges,
    totalCandidateCount: order.length,
    truncated: order.length > selected.length,
    limit,
  };
}

function hashString(value) {
  let hash = 2166136261;
  const text = String(value);
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

const SPRING_BY_TYPE = {
  required: { length: 126, stiffness: 0.026 },
  optional: { length: 156, stiffness: 0.016 },
  conflict: { length: 144, stiffness: 0.02 },
};

/**
 * 初始化星图物理模拟：节点从紧凑的确定性初始位置出发，
 * 通过节点间斥力、连线弹簧引力与向心引力逐步舒展并稳定。
 */
export function createSimulation(nodes, edges, options = {}) {
  if (!Array.isArray(nodes) || !nodes.length) {
    return {
      nodes: [],
      edges: [],
      links: [],
      iterations: 0,
      totalIterations: 0,
      alpha: 0,
      alphaDecay: 1,
      aspect: 1.6,
      horizontalStretch: 1,
    };
  }
  const parsedAspect = Number(options.aspect);
  const aspect = Number.isFinite(parsedAspect) && parsedAspect > 1 ? parsedAspect : 1.6;
  const horizontalStretch = Math.sqrt(aspect);
  const rootNodes = nodes.filter((node) => node.role === "root");
  const rootIndex = new Map(rootNodes.map((node, index) => [node.id, index]));

  const layout = nodes.map((node) => {
    let x = 0;
    let y = 0;
    if (node.role === "root") {
      const index = rootIndex.get(node.id) || 0;
      if (rootNodes.length > 1) {
        const angle = (Math.PI * 2 * index) / rootNodes.length - Math.PI / 2;
        x = Math.cos(angle) * 38 * horizontalStretch;
        y = Math.sin(angle) * 38;
      }
    } else {
      const angle = ((hashString(`${node.id}:angle`) % 3600) / 3600) * Math.PI * 2;
      const distanceBase = 42 + Math.min(node.distance || 1, 4) * 18;
      const jitter = (hashString(node.id) % 17) - 8;
      x = Math.cos(angle) * (distanceBase + jitter) * horizontalStretch;
      y = Math.sin(angle) * (distanceBase + jitter);
    }
    return {
      ...node,
      x,
      y,
      startX: x,
      startY: y,
      vx: 0,
      vy: 0,
      radius: node.role === "root" ? 14 : 9,
    };
  });

  const byId = new Map(layout.map((node) => [node.id, node]));
  const links = (Array.isArray(edges) ? edges : [])
    .map((edge) => ({ ...edge, a: byId.get(edge.source), b: byId.get(edge.target) }))
    .filter((edge) => edge.a && edge.b && edge.a !== edge.b);

  const parsedIterations = Number(options.iterations);
  const totalIterations =
    Number.isFinite(parsedIterations) && parsedIterations > 0
      ? Math.floor(parsedIterations)
      : Math.max(300, Math.min(520, 340 + layout.length * 4));

  return {
    nodes: layout,
    edges: links.map(({ a, b, ...edge }) => edge),
    links,
    iterations: 0,
    totalIterations,
    alpha: 1,
    alphaDecay: 1 / totalIterations,
    aspect,
    horizontalStretch,
  };
}

/**
 * 重新激活已冷却的模拟（例如拖拽节点后），让其随物理逐步衰减稳定。
 */
export function reheatSimulation(simulation, alpha = 0.35) {
  if (!simulation) return simulation;
  simulation.alpha = Math.max(simulation.alpha || 0, alpha);
  return simulation;
}

/**
 * 推进物理模拟若干步：节点间斥力 + 连线弹簧引力 + 向心引力，
 * alpha 随步数逐步冷却；支持通过 reheatSimulation 重新激活交互式运动。
 */
export function stepSimulation(simulation, steps = 1) {
  if (!simulation || !Array.isArray(simulation.nodes) || !simulation.nodes.length) {
    return simulation;
  }
  const { nodes: layout, links } = simulation;
  const aspect = simulation.aspect || 1.6;
  const alphaDecay = simulation.alphaDecay || 0.003;
  const stepsToRun = Math.max(0, Math.floor(steps));
  for (
    let stepIndex = 0;
    stepIndex < stepsToRun && simulation.alpha > 0;
    stepIndex += 1
  ) {
    const energy = 0.16 + 0.46 * Math.max(0, simulation.alpha);

    for (let i = 0; i < layout.length; i += 1) {
      const a = layout[i];
      for (let j = i + 1; j < layout.length; j += 1) {
        const b = layout[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let dist2 = dx * dx + dy * dy;
        if (dist2 < 0.01) {
          const seed = hashString(`${a.id}|${b.id}`) % 360;
          dx = Math.cos((seed * Math.PI) / 180) * 0.1;
          dy = Math.sin((seed * Math.PI) / 180) * 0.1;
          dist2 = 0.01;
        }
        const dist = Math.sqrt(dist2);
        const minDist = a.radius + b.radius + 26;
        const repulsion = (6800 * energy) / dist2;
        const overlap = dist < minDist ? (minDist - dist) * 0.78 * energy : 0;
        const force = repulsion + overlap;
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.vx -= fx;
        a.vy -= fy;
        b.vx += fx;
        b.vy += fy;
      }
    }

    for (const edge of links) {
      const a = edge.a;
      const b = edge.b;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      if (dx === 0 && dy === 0) continue;
      const dist = Math.max(1, Math.sqrt(dx * dx + dy * dy));
      const spring = SPRING_BY_TYPE[edge.type] || SPRING_BY_TYPE.optional;
      const force = (dist - spring.length) * spring.stiffness * energy;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      a.vx += fx;
      a.vy += fy;
      b.vx -= fx;
      b.vy -= fy;
    }

    for (const node of layout) {
      if (node.fixed) {
        node.vx = 0;
        node.vy = 0;
        node.x = Number.isFinite(node.x) ? node.x : 0;
        node.y = Number.isFinite(node.y) ? node.y : 0;
        continue;
      }
      const pull = node.role === "root" ? 0.018 : 0.0052;
      node.vx -= (node.x * pull * energy) / (aspect * aspect);
      node.vy -= node.y * pull * energy;
      node.vx *= 0.9;
      node.vy *= 0.9;
      const speed = Math.hypot(node.vx, node.vy);
      const maxSpeed = node.role === "root" ? 4 : 8;
      if (speed > maxSpeed) {
        node.vx = (node.vx / speed) * maxSpeed;
        node.vy = (node.vy / speed) * maxSpeed;
      }
      node.x += node.vx;
      node.y += node.vy;
      const radial = Math.hypot(node.x, node.y);
      if (radial > 1200) {
        node.x = (node.x / radial) * 1200;
        node.y = (node.y / radial) * 1200;
      }
    }
    simulation.alpha = Math.max(0, simulation.alpha - alphaDecay);
    if (simulation.alpha < 1e-9) simulation.alpha = 0;
    simulation.iterations += 1;
  }

  if (simulation.alpha <= 0) {
    for (const node of layout) {
      if (!node.fixed) {
        node.x = Number.isFinite(node.x) ? node.x : 0;
        node.y = Number.isFinite(node.y) ? node.y : 0;
      }
      node.vx = 0;
      node.vy = 0;
    }
  }
  return simulation;
}

/**
 * 同步完成整轮模拟，返回最终布局（用于测试或静态场景）。
 */
export function createForceLayout(nodes, edges, options = {}) {
  const simulation = createSimulation(nodes, edges, options);
  stepSimulation(simulation, simulation.totalIterations + 2);
  return {
    nodes: simulation.nodes,
    edges: simulation.edges,
  };
}

/**
 * 计算使所有节点（含标签余量）完整落入视野的相机参数。
 */
export function computeViewFit(
  nodes,
  { width, height, padding = 42, minZoom = 0.2, maxZoom = 1.35, labelReserve = 140 } = {}
) {
  if (!Array.isArray(nodes) || !nodes.length || width <= 0 || height <= 0) {
    return { x: 0, y: 0, zoom: 1 };
  }
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const node of nodes) {
    if (!Number.isFinite(node.x) || !Number.isFinite(node.y)) continue;
    minX = Math.min(minX, node.x);
    maxX = Math.max(maxX, node.x);
    minY = Math.min(minY, node.y);
    maxY = Math.max(maxY, node.y);
  }
  if (!Number.isFinite(minX)) return { x: 0, y: 0, zoom: 1 };
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  const spanX = Math.max(90, maxX - minX + labelReserve);
  const spanY = Math.max(80, maxY - minY + 30);
  const zoom = Math.max(
    minZoom,
    Math.min(maxZoom, width / (spanX + padding * 2), height / (spanY + padding * 2))
  );
  return { x: centerX, y: centerY, zoom };
}
