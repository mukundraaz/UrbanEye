import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  EmptyState,
  ErrorBanner,
  IssueStatusBadge,
  LoadingBlock,
  LocationBadge,
  SeverityBadge,
  SeverityBreakdown,
  StatCard,
} from '../components/ui.jsx';
import { dashboardApi, detectionsApi, formatDateTime, formatPercent, systemApi, titleCase } from '../services/api.js';

export default function DashboardPage() {
  const [stats, setStats] = useState(null);
  const [recent, setRecent] = useState([]);
  const [model, setModel] = useState(null);
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async (signal) => {
    setLoading(true);
    setError('');
    try {
      const [statsData, recentData, modelData, healthData] = await Promise.all([
        dashboardApi.stats(signal),
        detectionsApi.list({ limit: 6 }, signal),
        systemApi.modelInfo(signal),
        systemApi.health(signal),
      ]);
      if (signal?.aborted) return;
      setStats(statsData);
      setRecent(recentData.items || []);
      setModel(modelData);
      setHealth(healthData);
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError(err.message || 'Could not load dashboard data.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  if (loading && !stats) return <LoadingBlock label="Loading dashboard from MySQL…" />;

  return (
    <div className="page-stack">
      <ErrorBanner message={error} onRetry={() => load()} />

      {health && !health.model?.ready && (
        <div className="alert alert-warning" role="alert">
          <div className="alert-content">
            <strong>AI model is not ready.</strong> {health.model?.error || 'Trained weights were not found.'} Upload
            and analysis are disabled until <code>ai_module/models/urbaneye_yolov8.pt</code> is available.
          </div>
        </div>
      )}
      {health && !health.database?.connected && (
        <div className="alert alert-error" role="alert">
          <div className="alert-content">
            <strong>MySQL is unreachable.</strong> {health.database?.error}
          </div>
        </div>
      )}

      {stats && (
        <>
          {stats.total_detections === 0 && (
            <div className="onboarding-card">
              <div>
                <h2>No detections yet</h2>
                <p>
                  Your dashboard is empty because no analyzed road footage exists in the database. Upload a road video
                  and run the trained model to see real measurements here.
                </p>
                <div className="onboarding-actions">
                  <Link to="/upload" className="btn btn-primary">
                    Upload road footage
                  </Link>
                  <Link to="/map" className="btn btn-secondary">
                    Open the map
                  </Link>
                </div>
              </div>
              <div className="onboarding-art" aria-hidden="true">
                ◉
              </div>
            </div>
          )}

          <section aria-labelledby="overview-heading">
            <div className="section-heading">
              <h2 id="overview-heading">Network overview</h2>
              <span className="section-note">
                <span className={`dot ${model?.ready ? 'dot-ok' : 'dot-bad'}`} />
                {model?.ready
                  ? `Trained YOLO ready · ${model.supported_classes.length} classes · ${model.pipeline?.device || 'cpu'}`
                  : 'Trained YOLO unavailable'}
                {health?.generated_at ? '' : ''}
              </span>
            </div>
            <div className="stat-grid">
              <StatCard
                label="Total detections"
                value={stats.total_detections}
                hint={`${stats.completed_videos} of ${stats.total_videos} video(s) analysed`}
                tone="navy"
                icon="▣"
              />
              <StatCard
                label="Potholes"
                value={stats.total_potholes}
                hint="Class: pothole"
                tone="orange"
                icon="◉"
              />
              <StatCard
                label="Road damage (cracks)"
                value={stats.total_road_damage}
                hint="Alligator + transverse + longitudinal cracks"
                tone="amber"
                icon="〰"
              />
              <StatCard
                label="High-severity detections"
                value={stats.high_severity_issues}
                hint={`Includes ${stats.critical_issues} critical · rule-based`}
                tone="red"
                icon="▲"
              />
              <StatCard
                label="GPS-located detections"
                value={stats.located_detections}
                hint={`${stats.gps_coverage_percent}% coverage · ${stats.unlocated_detections} without coordinates`}
                tone="teal"
                icon="◈"
              />
              <StatCard
                label="Open issues"
                value={stats.open_issues}
                hint={`${stats.resolved_issues} resolved of ${stats.total_issues} total`}
                tone="default"
                icon="✎"
              />
            </div>
          </section>

          <div className="dashboard-grid">
            <section className="card">
              <div className="card-header">
                <h3 className="card-title">Detections by severity</h3>
                <span className="card-note">Assigned by the rule-based severity module</span>
              </div>
              <div className="card-body">
                <SeverityBreakdown bySeverity={stats.by_severity} />
                <p className="helper-text">
                  Rules: class base severity + one level for confidence ≥{' '}
                  {(Number(model?.severity_module?.confidence_boost_threshold ?? 0.7) * 100).toFixed(0)}% and one level
                  for large boxes (≥ {(Number(model?.severity_module?.large_bbox_ratio ?? 0.03) * 100).toFixed(0)}% of
                  frame). YOLO itself does not predict severity.
                </p>
              </div>
            </section>

            <section className="card">
              <div className="card-header">
                <h3 className="card-title">Detections by class</h3>
                <span className="card-note">Only classes present in the trained weights</span>
              </div>
              <div className="card-body">
                {stats.supported_classes.length === 0 ? (
                  <p className="muted">No classes reported.</p>
                ) : (
                  <div className="class-list">
                    {stats.supported_classes.map((item) => {
                      const count = Number(stats.by_class?.[item.name] || 0);
                      const max = Math.max(1, ...Object.values(stats.by_class || {}).map(Number));
                      return (
                        <div className="class-row" key={item.name}>
                          <div className="class-row-head">
                            <span className="class-dot" style={{ background: item.color }} />
                            <span className="class-name">{item.display_name}</span>
                            <span className="class-count">{count}</span>
                          </div>
                          <div className="breakdown-track">
                            <div
                              className="breakdown-fill"
                              style={{ width: `${(count / max) * 100}%`, background: item.color }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
                <p className="helper-text">{stats.road_damage_definition}</p>
              </div>
            </section>

            <section className="card">
              <div className="card-header">
                <h3 className="card-title">Issue pipeline</h3>
                <span className="card-note">Every detection creates an issue</span>
              </div>
              <div className="card-body">
                <div className="issue-pipeline">
                  {['open', 'assigned', 'in_progress', 'resolved'].map((status) => (
                    <div className="pipeline-item" key={status}>
                      <IssueStatusBadge status={status} />
                      <span className="pipeline-count">{Number(stats.by_issue_status?.[status] || 0)}</span>
                    </div>
                  ))}
                </div>
                <div className="pipeline-footer">
                  <div>
                    <span className="pipeline-footer-value">{stats.total_gps_records}</span>
                    <span className="pipeline-footer-label">GPS track points stored</span>
                  </div>
                  <div>
                    <span className="pipeline-footer-value">{formatPercent(stats.gps_coverage_percent / 100)}</span>
                    <span className="pipeline-footer-label">GPS coverage of detections</span>
                  </div>
                </div>
                <Link to="/issues" className="btn btn-secondary btn-block btn-sm">
                  Manage issues
                </Link>
              </div>
            </section>
          </div>

          <section className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">Requested road categories not supported by this model</h3>
                <p className="card-note">
                  The loaded weights are trained on four pavement-defect classes. These categories are shown as
                  unavailable rather than as fabricated zero counts.
                </p>
              </div>
            </div>
            <div className="card-body">
              <div className="unsupported-grid">
                {[
                  { key: 'waterlogging', label: 'Waterlogging', value: stats.total_waterlogging, icon: '≈' },
                  {
                    key: 'missing_zebra_crossing',
                    label: 'Missing Zebra Crossing',
                    value: stats.total_missing_zebra_crossings,
                    icon: '▤',
                  },
                  { key: 'road_obstruction', label: 'Road Obstruction', value: stats.total_road_obstructions, icon: '⛌' },
                ].map((item) => (
                  <div className="unsupported-card" key={item.key}>
                    <div className="unsupported-icon" aria-hidden="true">
                      {item.icon}
                    </div>
                    <div className="unsupported-info">
                      <div className="unsupported-label">{item.label}</div>
                      <div className="unsupported-value">
                        {item.value === null || item.value === undefined ? 'Unavailable' : item.value}
                      </div>
                      <div className="unsupported-note">No detection class in trained weights</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          <section className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">Recent detections</h3>
                <p className="card-note">Latest rows from the detections table</p>
              </div>
              <Link to="/results" className="btn btn-sm btn-secondary">
                View all results
              </Link>
            </div>
            <div className="card-body">
              {recent.length === 0 ? (
                <EmptyState
                  icon="▣"
                  title="Nothing detected yet"
                  action={
                    <Link to="/upload" className="btn btn-primary btn-sm">
                      Upload a video to begin
                    </Link>
                  }
                >
                  Once a video has been analysed, its strongest detections appear here with severity, confidence and
                  location status.
                </EmptyState>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Detection</th>
                        <th>Class</th>
                        <th>Confidence</th>
                        <th>Severity</th>
                        <th>Frame time</th>
                        <th>Location</th>
                        <th>Issue</th>
                        <th>Recorded</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recent.map((item) => (
                        <tr key={item.id}>
                          <td>
                            <Link
                              to={`/results?video=${item.video_id}&detection=${item.id}`}
                              className="link-strong mono"
                            >
                              {item.detection_code}
                            </Link>
                          </td>
                          <td>{titleCase(item.class_name)}</td>
                          <td>{Math.round(item.confidence * 100)}%</td>
                          <td>
                            <SeverityBadge severity={item.severity} />
                          </td>
                          <td>{Number(item.frame_timestamp).toFixed(2)} s</td>
                          <td>
                            <LocationBadge status={item.location_status} />
                          </td>
                          <td>{item.issue ? <IssueStatusBadge status={item.issue.issue_status} /> : '—'}</td>
                          <td>{formatDateTime(item.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
