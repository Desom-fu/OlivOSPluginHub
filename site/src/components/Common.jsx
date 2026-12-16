import { safeUrl, TRUST_LABELS } from "../lib/feed.js";

export function ExternalLink({ href, children, className }) {
  const url = safeUrl(href);
  if (!url) return null;
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className={className}>
      {children}
    </a>
  );
}

export function TrustBadge({ trustTier }) {
  return (
    <span className={`badge badge-${trustTier}`}>
      {TRUST_LABELS[trustTier] || trustTier}
    </span>
  );
}

export function StateBox({ title, message, action, role = "status" }) {
  return (
    <div className="state-box" role={role}>
      {title ? <h2>{title}</h2> : null}
      {message ? <p>{message}</p> : null}
      {action || null}
    </div>
  );
}

export function LoadingBox({ text = "正在加载插件市场数据…" }) {
  return (
    <div className="state-box" role="status">
      <div className="spinner" aria-hidden="true" />
      <p>{text}</p>
    </div>
  );
}
