import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import DetectionDetailModal from '../components/DetectionDetailModal.jsx';
import {
  EmptyState,
  ErrorBanner,
  IssueStatusBadge,
  LoadingBlock,
  LocationBadge,
  Pagination,
  SeverityBadge,
  SuccessBanner,
} from '../components/ui.jsx';
import {
  ISSUE_STATUSES,
  SEVERITY_ORDER,
  formatCoord,
  formatDateTime,
  issuesApi,
  systemApi,
  titleCase,
} from '../services/api.js';

const PAGE_SIZE = 8;

function IssueThumb({ issue, onOpen }) {
  const [failed, setFailed] = useState(false);
  const detection = issue.detection;
  if (!detection) return null;
  return (
    <button type="button" className="issue-thumb-button" onClick={onOpen} aria-label="Open detection details">
      {failed ? (
        <span className="issue-thumb-fallback">Frame unavailable</span>
      ) : (
        <img
          className="issue-thumb"
          src={detection.annotated_frame_url}
          alt={`Annotated frame for ${detection.detection_code}`}
          loading="lazy"
          onError={() => setFailed(true)}
        />
      )}
    </button>
  );
}

export default function IssuesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const detectionFilter = searchParams.get('detection') ? Number(searchParams.get('detection')) : null;

  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [departments, setDepartments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [statusFilter, setStatusFilter] = useState('all');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [departmentFilter, setDepartmentFilter] = useState('all');
  const [skip, setSkip] = useState(0);
  const [refreshTick, setRefreshTick] = useState(0);

  const [deptChoice, setDeptChoice] = useState({});
  const [statusChoice, setStatusChoice] = useState({});
  const [savingKey, setSavingKey] = useState('');
  const [actionError, setActionError] = useState('');
  const [toast, setToast] = useState('');
  const [detailId, setDetailId] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    systemApi
      .departments(controller.signal)
      .then((deptData) => {
        if (controller.signal.aborted) return;
        setDepartments(deptData.items || []);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [refreshTick]);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true);
      setError('');
      try {
        if (detectionFilter !== null) {
          const data = await issuesApi.list({ limit: 200 }, controller.signal);
          if (controller.signal.aborted) return;
          const matched = (data.items || []).filter((item) => item.detection_id === detectionFilter);
          setItems(matched);
          setTotal(matched.length);
        } else {
          const data = await issuesApi.list(
            {
              issue_status: statusFilter,
              severity: severityFilter,
              department_id: departmentFilter === 'all' ? undefined : departmentFilter,
              skip,
              limit: PAGE_SIZE,
            },
            controller.signal
          );
          if (controller.signal.aborted) return;
          setItems(data.items || []);
          setTotal(data.total || 0);
        }
      } catch (err) {
        if (err.name === 'AbortError') return;
        setError(err.message || 'Could not load issues.');
        setItems([]);
        setTotal(0);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    load();
    return () => controller.abort();
  }, [statusFilter, severityFilter, departmentFilter, skip, detectionFilter, refreshTick]);

  const refresh = useCallback(() => setRefreshTick((tick) => tick + 1), []);

  async function handleAssign(issue) {
    const chosen = deptChoice[issue.id] ?? (issue.department_id ? String(issue.department_id) : '');
    if (!chosen) {
      setActionError(`Choose a department for issue #${issue.id} before assigning.`);
      setToast('');
      return;
    }
    setSavingKey(`assign:${issue.id}`);
    setActionError('');
    setToast('');
    try {
      const updated = await issuesApi.assign(issue.id, Number(chosen));
      setToast(
        `Issue #${updated.id} assigned to ${updated.department_name || 'department'} (status: ${titleCase(updated.issue_status)}).`
      );
      setDeptChoice((prev) => {
        const next = { ...prev };
        delete next[issue.id];
        return next;
      });
      refresh();
    } catch (err) {
      setActionError(err.message || `Could not assign issue #${issue.id}.`);
    } finally {
      setSavingKey('');
    }
  }

  async function handleStatus(issue) {
    const chosen = statusChoice[issue.id] ?? issue.issue_status;
    setSavingKey(`status:${issue.id}`);
    setActionError('');
    setToast('');
    try {
      const updated = await issuesApi.updateStatus(issue.id, chosen);
      setToast(`Issue #${updated.id} status updated to ${titleCase(updated.issue_status)}.`);
      setStatusChoice((prev) => {
        const next = { ...prev };
        delete next[issue.id];
        return next;
      });
      refresh();
    } catch (err) {
      setActionError(err.message || `Could not update issue #${issue.id}.`);
    } finally {
      setSavingKey('');
    }
  }

  function clearDeepLink() {
    setSearchParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        next.delete('detection');
        return next;
      },
      { replace: true }
    );
  }

  function resetFilters() {
    setStatusFilter('all');
    setSeverityFilter('all');
    setDepartmentFilter('all');
    setSkip(0);
  }

  const filtersActive = statusFilter !== 'all' || severityFilter !== 'all' || departmentFilter !== 'all';

  return (
    <div className="page-stack">
      <section className="card filter-card">
        <div className="card-body">
          <div className="issues-toolbar">
            <div className="form-group">
              <label className="form-label" htmlFor="issues-status">
                Issue status
              </label>
              <select
                id="issues-status"
                className="form-select"
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value);
                  setSkip(0);
                }}
                disabled={detectionFilter !== null}
              >
                <option value="all">All statuses</option>
                {ISSUE_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {titleCase(status)}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="issues-severity">
                Detection severity
              </label>
              <select
                id="issues-severity"
                className="form-select"
                value={severityFilter}
                onChange={(event) => {
                  setSeverityFilter(event.target.value);
                  setSkip(0);
                }}
                disabled={detectionFilter !== null}
              >
                <option value="all">All severities</option>
                {SEVERITY_ORDER.map((level) => (
                  <option key={level} value={level}>
                    {titleCase(level)}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="issues-department">
                Department
              </label>
              <select
                id="issues-department"
                className="form-select"
                value={departmentFilter}
                onChange={(event) => {
                  setDepartmentFilter(event.target.value);
                  setSkip(0);
                }}
                disabled={detectionFilter !== null}
              >
                <option value="all">All departments</option>
                {departments.map((department) => (
                  <option key={department.id} value={String(department.id)}>
                    {department.department_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="filter-actions">
              <button type="button" className="btn btn-secondary btn-sm" onClick={refresh} disabled={loading}>
                Refresh
              </button>
              {filtersActive && detectionFilter === null && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={resetFilters}>
                  Clear filters
                </button>
              )}
            </div>
          </div>
          {detectionFilter !== null && (
            <div className="deep-link-banner">
              <span>
                Showing the issue created for <strong>detection #{detectionFilter}</strong>.
              </span>
              <button type="button" className="btn btn-ghost btn-sm" onClick={clearDeepLink}>
                Show all issues
              </button>
            </div>
          )}
        </div>
      </section>

      {toast && <SuccessBanner onDismiss={() => setToast('')}>{toast}</SuccessBanner>}
      {actionError && <ErrorBanner message={actionError} onDismiss={() => setActionError('')} />}
      {error && <ErrorBanner message={error} onRetry={refresh} />}

      <div className="results-count-bar">
        <span>
          <strong>{total}</strong> issue(s) {detectionFilter !== null ? 'matching the selected detection' : 'found'}
        </span>
      </div>

      {loading && items.length === 0 ? (
        <LoadingBlock label="Loading issues…" />
      ) : items.length === 0 ? (
        error ? null : detectionFilter !== null ? (
          <EmptyState
            icon="✎"
            title="No issue for that detection"
            action={
              <button type="button" className="btn btn-secondary" onClick={clearDeepLink}>
                Show all issues
              </button>
            }
          >
            The requested detection either does not exist or has no linked issue.
          </EmptyState>
        ) : filtersActive ? (
          <EmptyState
            icon="⌕"
            title="No issues match these filters"
            action={
              <button type="button" className="btn btn-secondary" onClick={resetFilters}>
                Clear filters
              </button>
            }
          >
            Try a different status, severity or department.
          </EmptyState>
        ) : (
          <EmptyState
            icon="✎"
            title="No issues yet"
            action={
              <Link to="/upload" className="btn btn-primary">
                Upload &amp; analyse a video
              </Link>
            }
          >
            An issue is created automatically for every detection produced by the AI pipeline. Nothing is shown here
            until real detections exist.
          </EmptyState>
        )
      ) : (
        <>
          <div className="issue-list">
            {items.map((issue) => {
              const detection = issue.detection || {};
              const busyAssign = savingKey === `assign:${issue.id}`;
              const busyStatus = savingKey === `status:${issue.id}`;
              const deptValue = deptChoice[issue.id] ?? (issue.department_id ? String(issue.department_id) : '');
              const statusValue = statusChoice[issue.id] ?? issue.issue_status;
              return (
                <article className="issue-card" key={issue.id}>
                  <div className="issue-card-head">
                    <div className="issue-card-title">
                      <span className="issue-id mono">ISSUE-{String(issue.id).padStart(5, '0')}</span>
                      <span className="issue-sep">·</span>
                      <span>{titleCase(detection.class_name)}</span>
                      {detection.display_name && <span className="muted">({detection.display_name})</span>}
                    </div>
                    <div className="issue-card-badges">
                      <SeverityBadge severity={detection.severity} />
                      <IssueStatusBadge status={issue.issue_status} />
                      {issue.department_name ? (
                        <span className="badge badge-dept">{issue.department_name}</span>
                      ) : (
                        <span className="badge badge-muted">Unassigned</span>
                      )}
                    </div>
                  </div>

                  <div className="issue-card-body">
                    <IssueThumb issue={issue} onOpen={() => setDetailId(issue.detection_id)} />

                    <div className="issue-details">
                      <div className="issue-detail-grid">
                        <div>
                          <span className="detail-label">Detection</span>
                          <button
                            type="button"
                            className="link-button mono"
                            onClick={() => setDetailId(issue.detection_id)}
                          >
                            {detection.detection_code || `#${issue.detection_id}`} → all fields
                          </button>
                        </div>
                        <div>
                          <span className="detail-label">Video</span>
                          <span>
                            {detection.video_id ? (
                              <Link to={`/results?video=${detection.video_id}`} className="text-link">
                                #{detection.video_id} · {detection.video_source || 'video'}
                              </Link>
                            ) : (
                              '—'
                            )}
                          </span>
                        </div>
                        <div>
                          <span className="detail-label">Confidence</span>
                          <span>
                            {detection.confidence !== undefined
                              ? `${(Number(detection.confidence) * 100).toFixed(1)}%`
                              : '—'}
                          </span>
                        </div>
                        <div>
                          <span className="detail-label">Frame timestamp</span>
                          <span>
                            {detection.frame_timestamp !== undefined
                              ? `${Number(detection.frame_timestamp).toFixed(2)} s`
                              : '—'}
                          </span>
                        </div>
                        <div>
                          <span className="detail-label">Location</span>
                          <span className="issue-location">
                            <LocationBadge status={detection.location_status} />
                            {detection.latitude !== null && detection.latitude !== undefined ? (
                              <span className="mono">
                                {formatCoord(detection.latitude)}, {formatCoord(detection.longitude)}
                              </span>
                            ) : (
                              <span className="muted">No coordinates</span>
                            )}
                          </span>
                        </div>
                        <div>
                          <span className="detail-label">Reported / updated</span>
                          <span>
                            {formatDateTime(issue.created_at)} / {formatDateTime(issue.updated_at)}
                          </span>
                        </div>
                      </div>

                      <div className="issue-controls">
                        <div className="issue-control">
                          <label className="form-label" htmlFor={`dept-${issue.id}`}>
                            Assign department
                          </label>
                          <div className="issue-control-row">
                            <select
                              id={`dept-${issue.id}`}
                              className="form-select"
                              value={deptValue}
                              onChange={(event) =>
                                setDeptChoice((prev) => ({ ...prev, [issue.id]: event.target.value }))
                              }
                              disabled={busyAssign || busyStatus}
                            >
                              <option value="">Select department…</option>
                              {departments.map((department) => (
                                <option key={department.id} value={String(department.id)}>
                                  {department.department_name}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => handleAssign(issue)}
                              disabled={busyAssign || busyStatus || !deptValue}
                            >
                              {busyAssign ? 'Assigning…' : issue.department_id ? 'Reassign' : 'Assign'}
                            </button>
                          </div>
                        </div>

                        <div className="issue-control">
                          <label className="form-label" htmlFor={`status-${issue.id}`}>
                            Update status
                          </label>
                          <div className="issue-control-row">
                            <select
                              id={`status-${issue.id}`}
                              className="form-select"
                              value={statusValue}
                              onChange={(event) =>
                                setStatusChoice((prev) => ({ ...prev, [issue.id]: event.target.value }))
                              }
                              disabled={busyAssign || busyStatus}
                            >
                              {ISSUE_STATUSES.map((status) => (
                                <option key={status} value={status}>
                                  {titleCase(status)}
                                </option>
                              ))}
                            </select>
                            <button
                              type="button"
                              className={`btn btn-sm ${statusValue === 'resolved' ? 'btn-success' : 'btn-primary'}`}
                              onClick={() => handleStatus(issue)}
                              disabled={busyAssign || busyStatus || statusValue === issue.issue_status}
                            >
                              {busyStatus ? 'Saving…' : statusValue === 'resolved' ? 'Mark resolved' : 'Update status'}
                            </button>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
          {detectionFilter === null && (
            <Pagination skip={skip} limit={PAGE_SIZE} total={total} onChange={setSkip} />
          )}
        </>
      )}

      {detailId && <DetectionDetailModal detectionId={detailId} onClose={() => setDetailId(null)} />}
    </div>
  );
}
