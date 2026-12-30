import { useEffect } from 'react';
import { SEVERITY_ORDER, titleCase } from '../services/api.js';

export function Spinner({ light = false, small = false }) {
  return (
    <span
      className={`spinner${light ? ' spinner-light' : ''}${small ? ' spinner-small' : ''}`}
      role="status"
      aria-label="Loading"
    />
  );
}

export function LoadingBlock({ label = 'Loading…' }) {
  return (
    <div className="loading-block">
      <Spinner />
      <span>{label}</span>
    </div>
  );
}

export function ErrorBanner({ message, onRetry, onDismiss }) {
  if (!message) return null;
  return (
    <div className="alert alert-error" role="alert">
      <div className="alert-content">
        <strong>Something went wrong.</strong> {message}
      </div>
      <div className="alert-actions">
        {onRetry && (
          <button type="button" className="btn btn-sm btn-secondary" onClick={onRetry}>
            Retry
          </button>
        )}
        {onDismiss && (
          <button type="button" className="btn btn-sm btn-ghost" onClick={onDismiss} aria-label="Dismiss">
            ✕
          </button>
        )}
      </div>
    </div>
  );
}

export function SuccessBanner({ children, onDismiss }) {
  if (!children) return null;
  return (
    <div className="alert alert-success" role="status">
      <div className="alert-content">{children}</div>
      {onDismiss && (
        <div className="alert-actions">
          <button type="button" className="btn btn-sm btn-ghost" onClick={onDismiss} aria-label="Dismiss">
            ✕
          </button>
        </div>
      )}
    </div>
  );
}

export function EmptyState({ icon = '◎', title, children, action }) {
  return (
    <div className="empty-state">
      <div className="empty-icon" aria-hidden="true">
        {icon}
      </div>
      <h3>{title}</h3>
      {children && <div className="empty-text">{children}</div>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  );
}

export function SeverityBadge({ severity }) {
  const value = String(severity || 'unknown').toLowerCase();
  return <span className={`badge badge-severity badge-${value}`}>{titleCase(value)}</span>;
}

export function IssueStatusBadge({ status }) {
  const value = String(status || 'unknown').toLowerCase();
  return <span className={`badge badge-status badge-${value}`}>{titleCase(value)}</span>;
}

export function LocationBadge({ status, hasCoords = false }) {
  const value = status || 'unavailable';
  const map = {
    gps_exact: { label: 'GPS exact', cls: 'badge-located' },
    gps_interpolated: { label: 'GPS interpolated', cls: 'badge-located' },
    manual: { label: 'GPS Available', cls: 'badge-located' },
    unavailable: hasCoords
      ? { label: 'GPS Available', cls: 'badge-located' }
      : { label: 'No GPS', cls: 'badge-muted' },
  };
  const info = map[value] || (hasCoords ? { label: 'GPS Available', cls: 'badge-located' } : { label: titleCase(value), cls: 'badge-muted' });
  return <span className={`badge ${info.cls}`}>{info.label}</span>;
}

export function Modal({ title, subtitle, onClose, children, size = 'md' }) {
  useEffect(() => {
    function onKey(event) {
      if (event.key === 'Escape') onClose();
    }
    document.addEventListener('keydown', onKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [onClose]);

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className={`modal modal-${size}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-header">
          <div>
            <h2 className="modal-title">{title}</h2>
            {subtitle && <p className="modal-subtitle">{subtitle}</p>}
          </div>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close dialog">
            ✕
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}

export function StatCard({ label, value, hint, tone = 'default', unavailable = false, icon }) {
  return (
    <div className={`stat-card stat-${tone}${unavailable ? ' stat-unavailable' : ''}`}>
      <div className="stat-top">
        <span className="stat-label">{label}</span>
        {icon && (
          <span className="stat-icon" aria-hidden="true">
            {icon}
          </span>
        )}
      </div>
      <div className="stat-value">
        {unavailable ? <span className="stat-na">Unavailable</span> : value}
      </div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function ProgressBar({ value, label }) {
  const safe = Math.max(0, Math.min(100, Number(value) || 0));
  return (
    <div className="progress-wrap">
      <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={safe}>
        <div className="progress-bar" style={{ width: `${safe}%` }} />
      </div>
      <div className="progress-label">{label || `${safe}%`}</div>
    </div>
  );
}

export function SeverityBreakdown({ bySeverity }) {
  const entries = SEVERITY_ORDER.map((level) => [level, Number(bySeverity?.[level] || 0)]);
  const total = entries.reduce((sum, [, count]) => sum + count, 0);
  return (
    <div className="breakdown-list">
      {entries.map(([level, count]) => {
        const percent = total > 0 ? (count / total) * 100 : 0;
        return (
          <div className="breakdown-row" key={level}>
            <div className="breakdown-head">
              <SeverityBadge severity={level} />
              <span className="breakdown-count">{count}</span>
            </div>
            <div className="breakdown-track">
              <div className={`breakdown-fill fill-${level}`} style={{ width: `${percent}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function Pagination({ skip, limit, total, onChange }) {
  if (!total || total <= limit) return null;
  const page = Math.floor(skip / limit) + 1;
  const pages = Math.ceil(total / limit);
  return (
    <div className="pagination">
      <button
        type="button"
        className="btn btn-sm btn-secondary"
        disabled={page <= 1}
        onClick={() => onChange(Math.max(0, skip - limit))}
      >
        ← Previous
      </button>
      <span className="pagination-info">
        Page {page} of {pages} · {total} total
      </span>
      <button
        type="button"
        className="btn btn-sm btn-secondary"
        disabled={page >= pages}
        onClick={() => onChange(skip + limit)}
      >
        Next →
      </button>
    </div>
  );
}
