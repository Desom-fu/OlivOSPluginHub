import test from "node:test";
import assert from "node:assert/strict";
import {
  buildRelationGraph,
  computeViewFit,
  createForceLayout,
  createSimulation,
  reheatSimulation,
  stepSimulation,
} from "./starMap.js";

function plugin(name, { required = [], optional = [], conflicts = [], status = "active" } = {}) {
  return {
    namespace: name,
    name: `${name} 插件`,
    status,
    latest: {
      dependencies: {
        plugins: required.map((namespace) => ({ namespace })),
        optional_plugins: optional.map((namespace) => ({ namespace })),
        conflicts: conflicts.map((namespace) => ({ namespace })),
      },
    },
  };
}

test("buildRelationGraph classifies roles and edge types", () => {
  const plugins = [
    plugin("App", {
      required: ["Core", "Mid"],
      optional: ["Opt"],
      conflicts: ["Bad"],
    }),
    plugin("Core"),
    plugin("Mid", { required: ["Core"] }),
    plugin("Opt"),
    plugin("Link", { optional: ["App"] }),
    plugin("Bad"),
    plugin("Downstream", { required: ["App"] }),
  ];
  const graph = buildRelationGraph(plugins, ["App"], { limit: 50 });
  assert.equal(graph.roots.length, 1);
  assert.equal(graph.totalCandidateCount, 7);
  assert.equal(graph.truncated, false);

  const roleOf = Object.fromEntries(graph.nodes.map((node) => [node.id, node.role]));
  assert.equal(roleOf.App, "root");
  assert.equal(roleOf.Core, "prerequisite");
  assert.equal(roleOf.Mid, "prerequisite");
  assert.equal(roleOf.Opt, "optional");
  assert.equal(roleOf.Link, "optional");
  assert.equal(roleOf.Bad, "conflict");
  // 定义：依赖当前插件的插件为当前插件的拓展插件
  assert.equal(roleOf.Downstream, "extension");

  const edge = (source, target, type) =>
    graph.edges.find((item) => item.source === source && item.target === target && item.type === type);
  assert.ok(edge("App", "Core", "required"));
  assert.ok(edge("App", "Mid", "required"));
  assert.ok(edge("Mid", "Core", "required"));
  assert.ok(edge("Opt", "App", "optional") || edge("App", "Opt", "optional"));
  assert.ok(edge("Link", "App", "optional"));
  assert.ok(edge("Bad", "App", "conflict") || edge("App", "Bad", "conflict"));
  assert.ok(edge("Downstream", "App", "required"));
});

test("buildRelationGraph deduplicates optional edge when required edge exists", () => {
  const plugins = [
    plugin("Root", { required: ["Dep"], optional: ["Dep"] }),
    plugin("Dep", { optional: ["Root"] }),
  ];
  const graph = buildRelationGraph(plugins, ["Root"], { limit: 50 });
  assert.equal(graph.edges.filter((item) => item.type === "required").length, 1);
  assert.equal(graph.edges.filter((item) => item.type === "optional").length, 0);
});

test("buildRelationGraph distinguishes single-direction and mutual optional edges", () => {
  const plugins = [
    plugin("A", { optional: ["B"] }),
    plugin("B"),
    plugin("C"),
    plugin("D", { optional: ["C"] }),
    plugin("E", { optional: ["F"] }),
    plugin("F", { optional: ["E"] }),
  ];
  const graph = buildRelationGraph(plugins, ["A", "C", "E"], { limit: 50 });
  const optionalEdges = graph.edges.filter((item) => item.type === "optional");
  const byPair = Object.fromEntries(
    optionalEdges.map((edge) => [[edge.source, edge.target].sort().join("|"), edge])
  );

  assert.equal(byPair["A|B"].source, "A");
  assert.equal(byPair["A|B"].target, "B");
  assert.equal(byPair["A|B"].mutual, false);

  assert.equal(byPair["C|D"].source, "D");
  assert.equal(byPair["C|D"].target, "C");
  assert.equal(byPair["C|D"].mutual, false);

  assert.equal(byPair["E|F"].mutual, true);
  assert.ok(byPair["E|F"].source && byPair["E|F"].target);
});

test("buildRelationGraph respects limit and always keeps all roots", () => {
  const plugins = [
    plugin("RootA", { optional: ["A1", "A2", "A3"] }),
    plugin("RootB"),
    plugin("A1"),
    plugin("A2"),
    plugin("A3"),
  ];
  const limited = buildRelationGraph(plugins, ["RootA", "RootB"], { limit: 3 });
  assert.equal(limited.nodes.length, 3);
  assert.equal(limited.truncated, true);
  assert.equal(limited.totalCandidateCount, 5);
  assert.ok(limited.nodes.some((node) => node.id === "RootA"));
  assert.ok(limited.nodes.some((node) => node.id === "RootB"));

  const rootsOnly = buildRelationGraph(plugins, ["RootA", "RootB"], { limit: 1 });
  assert.equal(rootsOnly.nodes.length, 2);
  assert.deepEqual(
    rootsOnly.nodes.map((node) => node.id).sort(),
    ["RootA", "RootB"]
  );
});

test("buildRelationGraph filters blocked and unlisted plugins", () => {
  const plugins = [
    plugin("Root", { required: ["Active", "Blocked", "Unlisted", "Deprecated"] }),
    plugin("Active"),
    plugin("Blocked", { status: "blocked" }),
    plugin("Unlisted", { status: "unlisted" }),
    plugin("Deprecated", { status: "deprecated" }),
  ];
  const graph = buildRelationGraph(plugins, ["Root"], { limit: 50 });
  const ids = graph.nodes.map((node) => node.id);
  assert.ok(ids.includes("Active"));
  assert.ok(ids.includes("Deprecated"));
  assert.ok(!ids.includes("Blocked"));
  assert.ok(!ids.includes("Unlisted"));
});

test("buildRelationGraph handles dependency cycles without looping", () => {
  const plugins = [
    plugin("A", { required: ["B"] }),
    plugin("B", { required: ["A"] }),
  ];
  const graph = buildRelationGraph(plugins, ["A"], { limit: 50 });
  assert.equal(graph.nodes.length, 2);
  assert.equal(graph.edges.filter((item) => item.type === "required").length, 2);
  const roleB = graph.nodes.find((node) => node.id === "B").role;
  assert.equal(roleB, "prerequisite");
});

test("buildRelationGraph treats reverse required dependents as extensions", () => {
  const plugins = [
    plugin("Base"),
    plugin("Child", { required: ["Base"] }),
    plugin("GrandChild", { required: ["Child"] }),
  ];
  const baseGraph = buildRelationGraph(plugins, ["Base"], { limit: 50 });
  const baseRoles = Object.fromEntries(baseGraph.nodes.map((node) => [node.id, node.role]));
  assert.equal(baseRoles.Base, "root");
  assert.equal(baseRoles.Child, "extension");
  assert.equal(baseRoles.GrandChild, "extension");
  assert.ok(baseGraph.edges.some((edge) => edge.source === "Child" && edge.target === "Base"));
  assert.ok(baseGraph.edges.some((edge) => edge.source === "GrandChild" && edge.target === "Child"));

  const childGraph = buildRelationGraph(plugins, ["Child"], { limit: 50 });
  const childRoles = Object.fromEntries(childGraph.nodes.map((node) => [node.id, node.role]));
  assert.equal(childRoles.Child, "root");
  assert.equal(childRoles.Base, "prerequisite");
  assert.equal(childRoles.GrandChild, "extension");
});

test("buildRelationGraph includes one-step outward neighbors of prerequisites only", () => {
  const plugins = [
    plugin("Root", { required: ["Core"], optional: ["Link"] }),
    plugin("Core", { optional: ["CoreOpt"], conflicts: ["CoreConf"] }),
    plugin("Link"),
    plugin("Sibling", { required: ["Core"] }),
    plugin("Extra", { required: ["Sibling"] }),
    plugin("CoreOpt"),
    plugin("CoreConf"),
  ];
  const graph = buildRelationGraph(plugins, ["Root"], { limit: 50 });
  assert.deepEqual(
    graph.nodes.map((node) => node.id).sort(),
    ["Core", "CoreConf", "CoreOpt", "Link", "Root", "Sibling"]
  );
  assert.equal(graph.nodes.some((node) => node.id === "Extra"), false);
  const roles = Object.fromEntries(graph.nodes.map((node) => [node.id, node.role]));
  assert.equal(roles.Root, "root");
  assert.equal(roles.Core, "prerequisite");
  assert.equal(roles.Link, "optional");
  assert.equal(roles.Sibling, "optional");
  assert.equal(roles.CoreOpt, "optional");
  assert.equal(roles.CoreConf, "conflict");
});

test("createForceLayout is deterministic and finite", () => {
  const plugins = [
    plugin("Root", { required: ["A", "B"], optional: ["C"] }),
    plugin("A"),
    plugin("B"),
    plugin("C"),
  ];
  const graph = buildRelationGraph(plugins, ["Root"], { limit: 50 });
  const first = createForceLayout(graph.nodes, graph.edges);
  const second = createForceLayout(graph.nodes, graph.edges);
  assert.equal(first.nodes.length, graph.nodes.length);
  for (const node of first.nodes) {
    assert.ok(Number.isFinite(node.x));
    assert.ok(Number.isFinite(node.y));
  }
  assert.deepEqual(
    first.nodes.map((node) => [node.id, Math.round(node.x * 1000), Math.round(node.y * 1000)]),
    second.nodes.map((node) => [node.id, Math.round(node.x * 1000), Math.round(node.y * 1000)])
  );
});

test("createSimulation expands outward under repulsion and settles under gravity/springs", () => {
  const plugins = [
    plugin("Root", { required: ["Core"], optional: ["L1", "L2", "L3", "L4", "L5"] }),
    plugin("Core"),
    plugin("L1"),
    plugin("L2"),
    plugin("L3"),
    plugin("L4"),
    plugin("L5"),
  ];
  const graph = buildRelationGraph(plugins, ["Root"], { limit: 50 });
  const simulation = createSimulation(graph.nodes, graph.edges, { aspect: 2 });
  const initialSpread = Math.max(
    ...simulation.nodes.map((node) => Math.hypot(node.startX, node.startY))
  );
  stepSimulation(simulation, simulation.totalIterations);
  const finalSpread = Math.max(
    ...simulation.nodes.map((node) => Math.hypot(node.x, node.y))
  );
  assert.ok(finalSpread > initialSpread * 1.4);
  for (const node of simulation.nodes) {
    assert.ok(Number.isFinite(node.x));
    assert.ok(Number.isFinite(node.y));
    assert.equal(node.vx, 0);
    assert.equal(node.vy, 0);
  }
});

test("reheatSimulation drives interactive movement when a node is dragged", () => {
  const plugins = [
    plugin("Root", { required: ["Core"] }),
    plugin("Core"),
    plugin("Other", { optional: ["Root"] }),
  ];
  const graph = buildRelationGraph(plugins, ["Root"], { limit: 50 });
  const simulation = createSimulation(graph.nodes, graph.edges, { aspect: 2 });
  stepSimulation(simulation, simulation.totalIterations + 2);
  assert.equal(simulation.alpha, 0);
  const before = new Map(
    simulation.nodes.map((node) => [node.id, { x: node.x, y: node.y }])
  );
  const dragged = simulation.nodes.find((node) => node.id === "Root");
  dragged.fixed = true;
  dragged.x += 120;
  dragged.y += 60;
  reheatSimulation(simulation, 0.45);
  assert.equal(simulation.alpha, 0.45);
  stepSimulation(simulation, 20);
  assert.ok(simulation.alpha < 0.45);
  const otherMoved = simulation.nodes
    .filter((node) => node.id !== "Root")
    .some((node) => {
      const original = before.get(node.id);
      return Math.hypot(node.x - original.x, node.y - original.y) > 0.1;
    });
  assert.equal(otherMoved, true);
  dragged.fixed = false;
});

test("computeViewFit returns bounded camera", () => {
  const nodes = [
    { id: "A", x: -100, y: 0 },
    { id: "B", x: 100, y: 40 },
  ];
  const fit = computeViewFit(nodes, { width: 800, height: 400 });
  assert.ok(Number.isFinite(fit.x));
  assert.ok(Number.isFinite(fit.y));
  assert.ok(fit.zoom >= 0.2);
  assert.ok(fit.zoom <= 1.35);
  assert.equal(fit.x, 0);
  assert.equal(fit.y, 20);
});
