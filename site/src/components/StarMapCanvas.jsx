import { useEffect, useRef, useState } from "react";
import {
  computeViewFit,
  createSimulation,
  reheatSimulation,
  stepSimulation,
  EDGE_LABELS,
  ROLE_LABELS,
} from "../lib/starMap.js";

const MIN_ZOOM = 0.15;
const MAX_ZOOM = 4;

const ROLE_COLORS = {
  root: "#00a0ea",
  prerequisite: "#e06c6c",
  extension: "#3aa4b5",
  optional: "#8a95a8",
  conflict: "#e39a3b",
};

const EDGE_COLORS = {
  required: "#e06c6c",
  optional: "#8a95a8",
  conflict: "#e39a3b",
};

function readPalette() {
  const styles = getComputedStyle(document.documentElement);
  const value = (name, fallback) => styles.getPropertyValue(name).trim() || fallback;
  return {
    text: value("--text", "#1f2937"),
    muted: value("--muted", "#64748b"),
    panel: value("--panel", "#ffffff"),
    panelSoft: value("--panel-soft", "#f4fbff"),
    accent: value("--accent", "#00a0ea"),
    line: value("--line", "#d8e6f0"),
    dark: document.documentElement.classList.contains("dark"),
  };
}

function nodeRadius(node) {
  return node.role === "root" ? 14 : 9;
}

function pointSegmentDistance(px, py, x1, y1, x2, y2) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const lengthSq = dx * dx + dy * dy;
  if (lengthSq === 0) return Math.hypot(px - x1, py - y1);
  let t = ((px - x1) * dx + (py - y1) * dy) / lengthSq;
  t = Math.max(0, Math.min(1, t));
  const projX = x1 + t * dx;
  const projY = y1 + t * dy;
  return Math.hypot(px - projX, py - projY);
}

export default function StarMapCanvas({
  graph,
  selectedId,
  onSelectNode,
  onOpenNode,
  resetToken,
  rootLegendLabel = "当前插件",
}) {
  const canvasRef = useRef(null);
  const controllerRef = useRef(null);
  const propsRef = useRef({ graph, selectedId, onSelectNode, onOpenNode, rootLegendLabel });
  propsRef.current = { graph, selectedId, onSelectNode, onOpenNode, rootLegendLabel };
  const [tooltip, setTooltip] = useState(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext("2d");
    if (!ctx) return undefined;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let layoutNodes = [];
    let edges = [];
    let nodeById = new Map();
    let camera = { x: 0, y: 0, zoom: 1 };
    let selected = null;
    let hoverId = null;
    let hoverEdgeId = null;
    let palette = readPalette();
    let fontFamily = getComputedStyle(document.body).fontFamily || "sans-serif";
    let simulation = null;
    let rafId = 0;
    let userInteracted = false;
    const reducedMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const pointers = new Map();
    let drag = null;
    let pinch = null;

    function resizeCanvas() {
      const host = canvas.parentElement;
      if (!host) return false;
      const rect = host.getBoundingClientRect();
      const nextWidth = Math.max(1, Math.round(rect.width));
      const nextHeight = Math.max(1, Math.round(rect.height));
      if (nextWidth === width && nextHeight === height) return false;
      width = nextWidth;
      height = nextHeight;
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      return true;
    }

    function screenToWorld(sx, sy) {
      return {
        x: camera.x + (sx - width / 2) / camera.zoom,
        y: camera.y + (sy - height / 2) / camera.zoom,
      };
    }

    function screenPositionOf(node) {
      return {
        sx: (node.x - camera.x) * camera.zoom + width / 2,
        sy: (node.y - camera.y) * camera.zoom + height / 2,
      };
    }

    function draw() {
      if (!ctx || width <= 0 || height <= 0) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      if (!layoutNodes.length) return;

      const screenNodes = layoutNodes.map((node) => ({
        node,
        sx: (node.x - camera.x) * camera.zoom + width / 2,
        sy: (node.y - camera.y) * camera.zoom + height / 2,
      }));
      const screenById = new Map(screenNodes.map((item) => [item.node.id, item]));

      const connected = new Set();
      if (selected) {
        connected.add(selected);
        for (const edge of edges) {
          if (edge.source === selected) connected.add(edge.target);
          if (edge.target === selected) connected.add(edge.source);
        }
      }
      const hoveredEdge = hoverEdgeId
        ? edges.find((edge) => edge.id === hoverEdgeId) || null
        : null;
      const orderedEdges = hoveredEdge
        ? [...edges.filter((edge) => edge.id !== hoveredEdge.id), hoveredEdge]
        : edges;

      for (const edge of orderedEdges) {
        const a = screenById.get(edge.source);
        const b = screenById.get(edge.target);
        if (!a || !b) continue;
        const required = edge.type === "required";
        const optional = edge.type === "optional";
        const arrowAtTarget = required || optional;
        const arrowAtSource = optional && edge.mutual === true;
        const isHover = edge.id === hoverEdgeId;
        const selectedEdge =
          Boolean(selected) && (edge.source === selected || edge.target === selected);
        const isHot = isHover || selectedEdge;
        const dimmed = Boolean(selected) && !selectedEdge && !isHover;
        let strokeColor = EDGE_COLORS[edge.type] || palette.muted;
        if (required) {
          const sourceRole = a.node.role;
          const targetRole = b.node.role;
          if (sourceRole === "extension") {
            // 拓展插件连向当前（根）插件时使用拓展配色；连向其他非当前插件节点时使用前置配色
            strokeColor =
              targetRole === "root" ? ROLE_COLORS.extension : EDGE_COLORS.required;
          } else if (targetRole === "extension") {
            strokeColor = ROLE_COLORS.extension;
          }
        }
        const ra = nodeRadius(a.node);
        const rb = nodeRadius(b.node);
        const dx = b.sx - a.sx;
        const dy = b.sy - a.sy;
        const dist = Math.hypot(dx, dy);
        if (dist <= ra + rb + 2) continue;
        const ux = dx / dist;
        const uy = dy / dist;
        const arrowSize = isHover ? 8 : isHot ? 7 : 5.5;
        const x1 = a.sx + ux * (ra + (arrowAtSource ? arrowSize : 0));
        const y1 = a.sy + uy * (ra + (arrowAtSource ? arrowSize : 0));
        const x2 = b.sx - ux * (rb + (arrowAtTarget ? arrowSize : 0));
        const y2 = b.sy - uy * (rb + (arrowAtTarget ? arrowSize : 0));

        ctx.save();
        ctx.globalAlpha = dimmed ? 0.12 : isHover ? 1 : isHot ? 0.98 : 0.72;
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = isHover ? 3 : isHot ? 2.2 : 1.4;
        if (isHover) {
          ctx.shadowColor = strokeColor;
          ctx.shadowBlur = 12;
        }
        if (optional) ctx.setLineDash([5, 5]);
        else if (edge.type === "conflict") ctx.setLineDash([6, 4]);
        else ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x2, y2);
        ctx.stroke();
        const drawArrow = (tipX, tipY, dirX, dirY) => {
          const px = -dirY;
          const py = dirX;
          const baseX = tipX - dirX * arrowSize;
          const baseY = tipY - dirY * arrowSize;
          ctx.beginPath();
          ctx.moveTo(tipX, tipY);
          ctx.lineTo(baseX + px * arrowSize * 0.55, baseY + py * arrowSize * 0.55);
          ctx.lineTo(baseX - px * arrowSize * 0.55, baseY - py * arrowSize * 0.55);
          ctx.closePath();
          ctx.fillStyle = strokeColor;
          ctx.fill();
        };
        if (arrowAtTarget || arrowAtSource) {
          ctx.setLineDash([]);
          if (arrowAtTarget) drawArrow(b.sx - ux * rb, b.sy - uy * rb, ux, uy);
          if (arrowAtSource) drawArrow(a.sx + ux * ra, a.sy + uy * ra, -ux, -uy);
        }
        ctx.restore();
      }

      for (const { node, sx, sy } of screenNodes) {
        const radius = nodeRadius(node);
        const dimmed = Boolean(selected) && !connected.has(node.id);
        const color = ROLE_COLORS[node.role] || palette.muted;
        const isSelected = node.id === selected;
        const isHover =
          node.id === hoverId ||
          Boolean(hoveredEdge && (hoveredEdge.source === node.id || hoveredEdge.target === node.id));

        ctx.save();
        ctx.globalAlpha = dimmed ? 0.28 : 1;

        if (isSelected || isHover) {
          ctx.globalAlpha = dimmed ? 0.08 : 0.22;
          ctx.beginPath();
          ctx.arc(sx, sy, radius + 8, 0, Math.PI * 2);
          ctx.fillStyle = color;
          ctx.fill();
          ctx.globalAlpha = dimmed ? 0.28 : 1;
        }

        ctx.beginPath();
        ctx.arc(sx, sy, radius, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.fill();

        if (node.role === "root") {
          ctx.lineWidth = 2.4;
          ctx.strokeStyle = palette.panel;
          ctx.stroke();
          ctx.beginPath();
          ctx.arc(sx, sy, radius + 3.5, 0, Math.PI * 2);
          ctx.lineWidth = 1.5;
          ctx.strokeStyle = palette.accent;
          ctx.stroke();
        } else if (node.role === "conflict") {
          ctx.lineWidth = 1.6;
          ctx.strokeStyle = palette.panel;
          ctx.stroke();
          ctx.setLineDash([3, 2]);
          ctx.beginPath();
          ctx.arc(sx, sy, radius + 3, 0, Math.PI * 2);
          ctx.lineWidth = 1.4;
          ctx.strokeStyle = color;
          ctx.stroke();
          ctx.setLineDash([]);
        } else {
          ctx.lineWidth = 1.6;
          ctx.strokeStyle = palette.panel;
          ctx.stroke();
        }

        if (isSelected) {
          ctx.beginPath();
          ctx.arc(sx, sy, radius + 6, 0, Math.PI * 2);
          ctx.lineWidth = 2;
          ctx.strokeStyle = palette.accent;
          ctx.stroke();
        }
        ctx.restore();
      }

      const rolePriority = {
        root: 0,
        prerequisite: 1,
        extension: 2,
        optional: 3,
        conflict: 4,
      };
      const labelCandidates = [...screenNodes].sort((a, b) => {
        const rank = (item) =>
          (item.node.id === selected ? -2 : 0) +
          (item.node.id === hoverId ? -1 : 0) +
          (rolePriority[item.node.role] ?? 5);
        return rank(a) - rank(b);
      });
      const placedLabels = [];
      for (const { node, sx, sy } of labelCandidates) {
        const isSelected = node.id === selected;
        const isHover =
          node.id === hoverId ||
          Boolean(hoveredEdge && (hoveredEdge.source === node.id || hoveredEdge.target === node.id));
        const dimmed = Boolean(selected) && !connected.has(node.id);
        const radius = nodeRadius(node);
        const label = node.name.length > 18 ? `${node.name.slice(0, 17)}…` : node.name;
        const labelX = sx + radius + 6;
        const labelY = sy;
        ctx.save();
        ctx.globalAlpha = dimmed ? 0.22 : 1;
        ctx.font = `${node.role === "root" || isSelected || isHover ? "700" : "500"} 12px ${fontFamily}`;
        const textWidth = ctx.measureText(label).width;
        const rect = {
          x1: labelX - 3,
          y1: labelY - 8,
          x2: labelX + textWidth + 3,
          y2: labelY + 8,
        };
        const mustShow = node.role === "root" || isSelected || isHover;
        const overlaps = placedLabels.some(
          (other) =>
            rect.x1 < other.x2 &&
            rect.x2 > other.x1 &&
            rect.y1 < other.y2 &&
            rect.y2 > other.y1
        );
        if (!mustShow && overlaps) {
          ctx.restore();
          continue;
        }
        placedLabels.push(rect);
        ctx.textBaseline = "middle";
        ctx.textAlign = "left";
        ctx.lineWidth = 3.5;
        ctx.strokeStyle = palette.panelSoft;
        ctx.strokeText(label, labelX, labelY);
        ctx.fillStyle = palette.text;
        ctx.fillText(label, labelX, labelY);
        ctx.restore();
      }
    }

    function scheduleSimulation() {
      if (rafId || !simulation) return;
      if (simulation.alpha <= 0.002) return;
      rafId = requestAnimationFrame(simulationTick);
    }

    function simulationTick() {
      rafId = 0;
      if (!simulation) return;
      const baseSteps = layoutNodes.length > 120 ? 1 : layoutNodes.length > 60 ? 2 : 3;
      const stepsPerFrame = drag && drag.mode === "node" ? baseSteps + 1 : baseSteps;
      stepSimulation(simulation, stepsPerFrame);
      draw();
      if (simulation.alpha > 0.002) {
        scheduleSimulation();
      }
    }

    function fitAll() {
      if (!layoutNodes.length) {
        camera = { x: 0, y: 0, zoom: 1 };
        return;
      }
      camera = computeViewFit(layoutNodes, { width, height, padding: 50, maxZoom: 1.3 });
    }

    function setGraph(nextGraph) {
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
      hoverId = null;
      hoverEdgeId = null;
      setTooltip(null);
      resizeCanvas();
      simulation = createSimulation(nextGraph?.nodes || [], nextGraph?.edges || [], {
        aspect: width > 0 && height > 0 ? Math.max(1, width / height) : 1.6,
      });
      // 先完整演算一次取得最终稳定布局，用于视野适配
      stepSimulation(simulation, simulation.totalIterations + 2);
      layoutNodes = simulation.nodes;
      edges = simulation.edges;
      nodeById = new Map(layoutNodes.map((node) => [node.id, node]));
      const requested = propsRef.current.selectedId;
      selected = requested && nodeById.has(requested) ? requested : null;
      userInteracted = false;
      fitAll();
      if (reducedMotion) {
        for (const node of simulation.nodes) {
          node.vx = 0;
          node.vy = 0;
        }
        simulation.alpha = 0;
        draw();
        return;
      }
      // 回到紧凑初始位置，让节点在引力/斥力作用下自行舒展
      for (const node of simulation.nodes) {
        node.fixed = false;
        node.x = node.startX;
        node.y = node.startY;
        node.vx = 0;
        node.vy = 0;
      }
      simulation.iterations = 0;
      simulation.alpha = 1;
      draw();
      scheduleSimulation();
    }

    function setSelected(id) {
      selected = id && nodeById.has(id) ? id : null;
      draw();
    }

    function resetView() {
      const roots = layoutNodes.filter((node) => node.role === "root");
      if (roots.length === 1) {
        camera = { x: roots[0].x, y: roots[0].y, zoom: 1 };
      } else if (roots.length > 1) {
        camera = computeViewFit(roots, {
          width,
          height,
          padding: 100,
          minZoom: 0.4,
          maxZoom: 1.25,
          labelReserve: 140,
        });
      } else {
        fitAll();
      }
      userInteracted = false;
      draw();
    }

    function findNodeAt(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const px = clientX - rect.left;
      const py = clientY - rect.top;
      for (let i = layoutNodes.length - 1; i >= 0; i -= 1) {
        const node = layoutNodes[i];
        const pos = screenPositionOf(node);
        if (Math.hypot(px - pos.sx, py - pos.sy) <= nodeRadius(node) + 6) return node;
      }
      return null;
    }

    function findEdgeAt(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const px = clientX - rect.left;
      const py = clientY - rect.top;
      let bestEdge = null;
      let bestDistance = 9;
      for (const edge of edges) {
        const a = nodeById.get(edge.source);
        const b = nodeById.get(edge.target);
        if (!a || !b) continue;
        const pa = screenPositionOf(a);
        const pb = screenPositionOf(b);
        const ra = nodeRadius(a);
        const rb = nodeRadius(b);
        const dx = pb.sx - pa.sx;
        const dy = pb.sy - pa.sy;
        const length = Math.hypot(dx, dy);
        if (length <= ra + rb + 2) continue;
        const ux = dx / length;
        const uy = dy / length;
        const x1 = pa.sx + ux * ra;
        const y1 = pa.sy + uy * ra;
        const x2 = pb.sx - ux * rb;
        const y2 = pb.sy - uy * rb;
        const distance = pointSegmentDistance(px, py, x1, y1, x2, y2);
        if (distance < bestDistance) {
          bestDistance = distance;
          bestEdge = edge;
        }
      }
      return bestEdge;
    }

    function zoomAt(clientX, clientY, factor) {
      const rect = canvas.getBoundingClientRect();
      const sx = clientX - rect.left;
      const sy = clientY - rect.top;
      const nextZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, camera.zoom * factor));
      if (nextZoom === camera.zoom) return;
      const world = screenToWorld(sx, sy);
      camera = {
        x: world.x - (sx - width / 2) / nextZoom,
        y: world.y - (sy - height / 2) / nextZoom,
        zoom: nextZoom,
      };
      userInteracted = true;
      draw();
    }

    function onWheel(event) {
      event.preventDefault();
      zoomAt(event.clientX, event.clientY, Math.exp(-event.deltaY * 0.0015));
    }

    function onPointerDown(event) {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      if (!layoutNodes.length) return;
      pointers.set(event.pointerId, { clientX: event.clientX, clientY: event.clientY });
      try {
        canvas.setPointerCapture(event.pointerId);
      } catch (_error) {
        // ignore unsupported pointer capture
      }
      if (hoverId !== null || hoverEdgeId !== null) {
        hoverId = null;
        hoverEdgeId = null;
        setTooltip(null);
      }
      if (pointers.size === 2) {
        const points = [...pointers.values()];
        const dist = Math.hypot(
          points[0].clientX - points[1].clientX,
          points[0].clientY - points[1].clientY
        );
        const rect = canvas.getBoundingClientRect();
        const midX = (points[0].clientX + points[1].clientX) / 2 - rect.left;
        const midY = (points[0].clientY + points[1].clientY) / 2 - rect.top;
        if (drag && drag.mode === "node") {
          const previous = nodeById.get(drag.nodeId);
          if (previous) previous.fixed = false;
        }
        pinch = {
          startDist: Math.max(1, dist),
          startZoom: camera.zoom,
          worldMid: screenToWorld(midX, midY),
        };
        drag = null;
        canvas.style.cursor = "grabbing";
        return;
      }
      if (pointers.size > 2) return;
      const hit = findNodeAt(event.clientX, event.clientY);
      if (hit) {
        const rect = canvas.getBoundingClientRect();
        const world = screenToWorld(event.clientX - rect.left, event.clientY - rect.top);
        hit.fixed = true;
        hit.vx = 0;
        hit.vy = 0;
        drag = {
          mode: "node",
          pointerId: event.pointerId,
          nodeId: hit.id,
          offsetX: world.x - hit.x,
          offsetY: world.y - hit.y,
          startX: event.clientX,
          startY: event.clientY,
          moved: false,
        };
      } else {
        drag = {
          mode: "pan",
          pointerId: event.pointerId,
          lastX: event.clientX,
          lastY: event.clientY,
          startX: event.clientX,
          startY: event.clientY,
          moved: false,
        };
      }
      canvas.style.cursor = "grabbing";
    }

    function onPointerMove(event) {
      if (pointers.has(event.pointerId)) {
        pointers.set(event.pointerId, { clientX: event.clientX, clientY: event.clientY });
      }
      if (pinch && pointers.size >= 2) {
        const points = [...pointers.values()].slice(0, 2);
        const dist = Math.hypot(
          points[0].clientX - points[1].clientX,
          points[0].clientY - points[1].clientY
        );
        const factor = dist / pinch.startDist;
        const nextZoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, pinch.startZoom * factor));
        const rect = canvas.getBoundingClientRect();
        const midX = (points[0].clientX + points[1].clientX) / 2 - rect.left;
        const midY = (points[0].clientY + points[1].clientY) / 2 - rect.top;
        camera = {
          x: pinch.worldMid.x - (midX - width / 2) / nextZoom,
          y: pinch.worldMid.y - (midY - height / 2) / nextZoom,
          zoom: nextZoom,
        };
        userInteracted = true;
        draw();
        return;
      }
      if (drag && drag.pointerId === event.pointerId) {
        if (Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) > 4) {
          drag.moved = true;
        }
        if (drag.mode === "pan") {
          const dx = event.clientX - drag.lastX;
          const dy = event.clientY - drag.lastY;
          drag.lastX = event.clientX;
          drag.lastY = event.clientY;
          camera = {
            ...camera,
            x: camera.x - dx / camera.zoom,
            y: camera.y - dy / camera.zoom,
          };
          userInteracted = true;
          draw();
          return;
        }
        if (drag.mode === "node") {
          const node = nodeById.get(drag.nodeId);
          if (!node) return;
          const rect = canvas.getBoundingClientRect();
          const world = screenToWorld(event.clientX - rect.left, event.clientY - rect.top);
          node.x = world.x - drag.offsetX;
          node.y = world.y - drag.offsetY;
          node.vx = 0;
          node.vy = 0;
          userInteracted = true;
          if (simulation) {
            reheatSimulation(simulation, 0.4);
            scheduleSimulation();
          }
          draw();
          return;
        }
      }
      if (event.pointerType === "mouse" && !drag && !pinch) {
        const hit = findNodeAt(event.clientX, event.clientY);
        if (hit) {
          const nextHover = hit.id;
          if (nextHover !== hoverId || hoverEdgeId !== null) {
            hoverId = nextHover;
            hoverEdgeId = null;
            draw();
            const rect = canvas.getBoundingClientRect();
            setTooltip({
              kind: "node",
              id: hit.id,
              x: event.clientX - rect.left,
              y: event.clientY - rect.top,
            });
          }
          canvas.style.cursor = "pointer";
          return;
        }
        const edgeHit = findEdgeAt(event.clientX, event.clientY);
        const nextEdgeId = edgeHit ? edgeHit.id : null;
        if (nextEdgeId !== hoverEdgeId || hoverId !== null) {
          hoverId = null;
          hoverEdgeId = nextEdgeId;
          draw();
          if (edgeHit) {
            const rect = canvas.getBoundingClientRect();
            setTooltip({
              kind: "edge",
              id: edgeHit.id,
              x: event.clientX - rect.left,
              y: event.clientY - rect.top,
            });
          } else {
            setTooltip(null);
          }
        }
        canvas.style.cursor = edgeHit ? "pointer" : "grab";
      }
    }

    function endPointer(event, cancelled) {
      pointers.delete(event.pointerId);
      try {
        canvas.releasePointerCapture(event.pointerId);
      } catch (_error) {
        // ignore
      }
      if (pinch) {
        if (pointers.size < 2) pinch = null;
        if (pointers.size === 0) {
          drag = null;
          canvas.style.cursor = "grab";
        }
        return;
      }
      if (drag && drag.pointerId === event.pointerId) {
        const current = drag;
        drag = null;
        canvas.style.cursor = "grab";
        if (current.mode === "node") {
          const node = nodeById.get(current.nodeId);
          if (node) {
            node.fixed = false;
            node.vx = 0;
            node.vy = 0;
          }
          if (!cancelled && current.moved && simulation) {
            reheatSimulation(simulation, 0.25);
            scheduleSimulation();
          }
        }
        if (!cancelled && !current.moved) {
          if (current.mode === "node") propsRef.current.onSelectNode?.(current.nodeId);
          else propsRef.current.onSelectNode?.(null);
        }
      }
    }

    function onPointerUp(event) {
      endPointer(event, false);
    }
    function onPointerCancel(event) {
      endPointer(event, true);
    }
    function onPointerLeave() {
      if (!drag && !pinch && (hoverId !== null || hoverEdgeId !== null)) {
        hoverId = null;
        hoverEdgeId = null;
        setTooltip(null);
        draw();
      }
      if (!drag && !pinch) canvas.style.cursor = "grab";
    }
    function onDoubleClick(event) {
      const hit = findNodeAt(event.clientX, event.clientY);
      if (hit) propsRef.current.onOpenNode?.(hit.id);
    }

    function refreshPalette() {
      palette = readPalette();
      fontFamily = getComputedStyle(document.body).fontFamily || "sans-serif";
      draw();
    }

    canvas.addEventListener("wheel", onWheel, { passive: false });
    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointercancel", onPointerCancel);
    canvas.addEventListener("pointerleave", onPointerLeave);
    canvas.addEventListener("dblclick", onDoubleClick);
    window.addEventListener("app:themechange", refreshPalette);
    const themeObserver =
      typeof MutationObserver !== "undefined"
        ? new MutationObserver(refreshPalette)
        : null;
    if (themeObserver) {
      themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["class"],
      });
    }
    const resizeObserver =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            if (resizeCanvas()) {
              if (!userInteracted) fitAll();
              draw();
            }
          })
        : null;
    if (resizeObserver && canvas.parentElement) {
      resizeObserver.observe(canvas.parentElement);
    }

    controllerRef.current = { setGraph, setSelected, resetView };

    return () => {
      cancelAnimationFrame(rafId);
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("pointercancel", onPointerCancel);
      canvas.removeEventListener("pointerleave", onPointerLeave);
      canvas.removeEventListener("dblclick", onDoubleClick);
      window.removeEventListener("app:themechange", refreshPalette);
      if (themeObserver) themeObserver.disconnect();
      if (resizeObserver) resizeObserver.disconnect();
      controllerRef.current = null;
      setTooltip(null);
    };
  }, []);

  useEffect(() => {
    controllerRef.current?.setGraph(graph);
  }, [graph]);

  useEffect(() => {
    controllerRef.current?.setSelected(selectedId);
  }, [selectedId]);

  useEffect(() => {
    if (resetToken > 0) controllerRef.current?.resetView();
  }, [resetToken]);

  const tooltipNode =
    tooltip && tooltip.kind === "node"
      ? graph.nodes.find((node) => node.id === tooltip.id) || null
      : null;
  const tooltipEdge =
    tooltip && tooltip.kind === "edge"
      ? graph.edges.find((edge) => edge.id === tooltip.id) || null
      : null;
  const edgeSource = tooltipEdge
    ? graph.nodes.find((node) => node.id === tooltipEdge.source) || null
    : null;
  const edgeTarget = tooltipEdge
    ? graph.nodes.find((node) => node.id === tooltipEdge.target) || null
    : null;
  const tooltipRole = tooltipNode
    ? tooltipNode.role === "root"
      ? rootLegendLabel
      : ROLE_LABELS[tooltipNode.role] || tooltipNode.role
    : "";
  const hasTooltip =
    Boolean(tooltip) && (Boolean(tooltipNode) || Boolean(tooltipEdge && edgeSource && edgeTarget));

  return (
    <div className="star-map-stage">
      <canvas
        ref={canvasRef}
        className="star-map-canvas"
        role="img"
        aria-label="插件关系星图画布，可切换关系列表查看详情"
      />
      {hasTooltip ? (
        <div
          className="star-map-tooltip"
          style={{ left: tooltip.x, top: tooltip.y }}
          role="status"
        >
          {tooltipNode ? (
            <>
              <strong>{tooltipNode.name}</strong>
              <div className="star-map-tooltip-meta">
                {tooltipNode.namespace} · {tooltipRole}
                {tooltipNode.plugin?.latest?.version
                  ? ` · v${tooltipNode.plugin.latest.version}(${tooltipNode.plugin.latest.svn ?? "?"})`
                  : ""}
              </div>
              <p>{tooltipNode.plugin?.summary || "暂无简介"}</p>
            </>
          ) : (
            <>
              <strong>{EDGE_LABELS[tooltipEdge.type] || tooltipEdge.type}</strong>
              <div className="star-map-tooltip-meta">
                {edgeSource.namespace}{" "}
                {tooltipEdge.type === "required"
                  ? "→"
                  : tooltipEdge.type === "optional"
                    ? tooltipEdge.mutual
                      ? "↔"
                      : "→"
                    : "—"}{" "}
                {edgeTarget.namespace}
              </div>
              <p>
                {tooltipEdge.type === "required"
                  ? `“${edgeSource.name}” 依赖前置插件 “${edgeTarget.name}”`
                  : tooltipEdge.type === "optional"
                    ? tooltipEdge.mutual
                      ? `“${edgeSource.name}” 与 “${edgeTarget.name}” 相互声明为可选联动`
                      : `“${edgeSource.name}” 可选联动 “${edgeTarget.name}”`
                    : `“${edgeSource.name}” 与 “${edgeTarget.name}” 存在冲突声明`}
              </p>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
