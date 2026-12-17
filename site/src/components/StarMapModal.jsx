import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { buildRelationGraph, ROLE_LABELS } from "../lib/starMap.js";
import { navigate } from "../lib/router.js";
import StarMapCanvas from "./StarMapCanvas.jsx";

export default function StarMapModal({
  open,
  onClose,
  plugins,
  rootNamespaces,
  title,
  rootLegendLabel = "当前插件",
  resetLabel = "回到当前插件位置",
  initialLimit = 50,
}) {
  const [limitInput, setLimitInput] = useState(String(initialLimit));
  const [limit, setLimit] = useState(initialLimit);
  const [selectedId, setSelectedId] = useState(null);
  const [resetToken, setResetToken] = useState(0);
  const dialogRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const rootsKey = Array.isArray(rootNamespaces)
    ? rootNamespaces.filter((item) => typeof item === "string" && item).join(",")
    : typeof rootNamespaces === "string"
      ? rootNamespaces
      : "";
  const roots = useMemo(() => (rootsKey ? rootsKey.split(",") : []), [rootsKey]);

  useEffect(() => {
    if (!open) return;
    setLimit(initialLimit);
    setLimitInput(String(initialLimit));
    setSelectedId(null);
    setResetToken(0);
  }, [open, rootsKey, initialLimit]);

  useEffect(() => {
    if (!open) return undefined;
    const previousFocus = document.activeElement;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusTimer = window.setTimeout(() => closeButtonRef.current?.focus(), 0);

    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current?.();
        return;
      }
      if (event.key !== "Tab") return;
      const dialog = dialogRef.current;
      if (!dialog) return;
      const focusable = [
        ...dialog.querySelectorAll(
          'button:not([disabled]), input:not([disabled]), a[href], summary, [tabindex]:not([tabindex="-1"])'
        ),
      ].filter((element) => element.getClientRects().length > 0);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || !dialog.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !dialog.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      if (previousFocus && typeof previousFocus.focus === "function") {
        previousFocus.focus();
      }
    };
  }, [open]);

  const graph = useMemo(() => {
    if (!open) {
      return {
        roots: [],
        nodes: [],
        edges: [],
        totalCandidateCount: 0,
        truncated: false,
        limit,
      };
    }
    return buildRelationGraph(plugins, roots, { limit });
  }, [open, plugins, roots, limit]);

  useEffect(() => {
    if (open && selectedId && !graph.nodes.some((node) => node.id === selectedId)) {
      setSelectedId(null);
    }
  }, [open, graph, selectedId]);

  if (!open) return null;

  const selectedNode = selectedId
    ? graph.nodes.find((node) => node.id === selectedId) || null
    : null;
  const selectedRoleLabel = selectedNode
    ? selectedNode.role === "root"
      ? rootLegendLabel
      : ROLE_LABELS[selectedNode.role] || selectedNode.role
    : "";
  const countText = graph.truncated
    ? `已显示 ${graph.nodes.length} / 共 ${graph.totalCandidateCount} 个`
    : `共 ${graph.nodes.length} 个`;

  const applyLimit = () => {
    const parsed = Number.parseInt(limitInput, 10);
    if (Number.isFinite(parsed) && parsed >= 1) {
      const nextLimit = Math.floor(parsed);
      setLimit(nextLimit);
      setLimitInput(String(nextLimit));
      setSelectedId(null);
    } else {
      setLimitInput(String(limit));
    }
  };

  const handleOpenPlugin = (namespace) => {
    onCloseRef.current?.();
    navigate(`#/plugin/${encodeURIComponent(namespace)}`);
  };

  const handleReset = () => {
    setSelectedId(null);
    setResetToken((value) => value + 1);
  };

  const legendItems = [
    ["root", rootLegendLabel],
    ["prerequisite", ROLE_LABELS.prerequisite],
    ["extension", ROLE_LABELS.extension],
    ["optional", ROLE_LABELS.optional],
    ["conflict", ROLE_LABELS.conflict],
  ];

  return createPortal(
    <div
      className="star-map-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onCloseRef.current?.();
      }}
    >
      <div
        ref={dialogRef}
        className="star-map-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="star-map-title"
      >
        <header className="star-map-header">
          <h2 id="star-map-title">{title}</h2>
          <button
            ref={closeButtonRef}
            type="button"
            className="star-map-close"
            onClick={() => onCloseRef.current?.()}
            aria-label="关闭星图"
            title="关闭星图"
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
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </header>

        <div className="star-map-toolbar">
          <button type="button" className="btn btn-sm star-map-reset-btn" onClick={handleReset}>
            <svg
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
              <circle cx="12" cy="12" r="7" />
              <circle cx="12" cy="12" r="2" />
              <line x1="12" y1="2" x2="12" y2="5" />
              <line x1="12" y1="19" x2="12" y2="22" />
              <line x1="2" y1="12" x2="5" y2="12" />
              <line x1="19" y1="12" x2="22" y2="12" />
            </svg>
            <span>{resetLabel}</span>
          </button>

          <label className="star-map-limit" htmlFor="star-map-limit-input">
            <span>插件数量限制</span>
            <input
              id="star-map-limit-input"
              type="number"
              min="1"
              step="1"
              inputMode="numeric"
              value={limitInput}
              onChange={(event) => setLimitInput(event.target.value)}
              onBlur={applyLimit}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  applyLimit();
                  event.currentTarget.blur();
                }
              }}
            />
          </label>

          <span className="star-map-count">{countText}</span>

          <div className="star-map-legend" aria-label="图例">
            {legendItems.map(([role, label]) => (
              <span key={role} className="star-map-legend-item">
                <span className={`star-map-legend-dot role-${role}`} aria-hidden="true" />
                {label}
              </span>
            ))}
          </div>
        </div>

        {graph.nodes.length ? (
          <StarMapCanvas
            graph={graph}
            selectedId={selectedId}
            onSelectNode={setSelectedId}
            onOpenNode={handleOpenPlugin}
            resetToken={resetToken}
            rootLegendLabel={rootLegendLabel}
          />
        ) : (
          <div className="star-map-empty">无法生成关系图：当前索引中未找到相关插件。</div>
        )}

        {selectedNode ? (
          <div className="star-map-selection">
            <div className="star-map-selection-main">
              <div className="star-map-selection-title">
                <strong>{selectedNode.name}</strong>
                <span className={`star-map-role-badge role-${selectedNode.role}`}>
                  {selectedRoleLabel}
                </span>
              </div>
              <p className="star-map-selection-meta">
                {selectedNode.namespace}
                {selectedNode.plugin?.author ? ` · ${selectedNode.plugin.author}` : ""}
                {selectedNode.plugin?.latest?.version
                  ? ` · v${selectedNode.plugin.latest.version}(${selectedNode.plugin.latest.svn ?? "?"})`
                  : ""}
              </p>
              <p className="star-map-selection-summary">
                {selectedNode.plugin?.summary || "暂无简介"}
              </p>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => handleOpenPlugin(selectedNode.id)}
            >
              查看插件详情
            </button>
          </div>
        ) : null}

        <div className="star-map-footer">
          <span>滚轮缩放 · 拖动空白平移 · 拖动节点调整 · 单击选中 · 双击进入插件详情</span>
          <span>
            {graph.nodes.length} 个节点 · {graph.edges.length} 条关系
          </span>
        </div>

        <details className="star-map-relations">
          <summary>关系列表（{graph.nodes.length}）</summary>
          <ul className="star-map-relation-list">
            {graph.nodes.map((node) => (
              <li key={node.id}>
                <button
                  type="button"
                  className="star-map-relation-node"
                  onClick={() => setSelectedId(node.id)}
                >
                  <span className={`star-map-legend-dot role-${node.role}`} aria-hidden="true" />
                  <span>{node.name}</span>
                  <span className="star-map-relation-ns">{node.namespace}</span>
                </button>
                <span className="star-map-role-label">
                  {node.role === "root" ? rootLegendLabel : ROLE_LABELS[node.role] || node.role}
                </span>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </div>,
    document.body
  );
}
