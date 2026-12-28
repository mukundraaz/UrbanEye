import { useCallback, useEffect, useMemo, useState } from 'react';
import { ErrorBanner, Spinner, SuccessBanner } from '../components/ui.jsx';
import {
  ISSUE_STATUSES,
  SEVERITY_ORDER,
  dashboardApi,
  detectionsApi,
  downloadReport,
  formatBytes,
  issuesApi,
  reportPaths,
  systemApi,
  titleCase,
  videosApi,
} from '../services/api.js';

const DETECTION_FIELDS = [
  'Detection ID & code',
  'Video ID & source filename',
  'Class name, display name & category',
  'Confidence score',
  'Bounding box x1, y1, x2, y2',
  'Frame timestamp (seconds)',
  'Latitude & longitude (empty when unavailable)',
  'Location status (gps_exact / gps_interpolated / unavailable)',
  'Rule-based severity',
  'Annotated frame path',
  'Issue ID, status & department',
  'Created timestamp (UTC)',
];

export default function ReportsPage() {
  const [videos, setVideos] = useState([]);
  const [modelInfo, setModelInfo] = useState(null);
  const [stats, setStats] = useState(null);

  const [videoId, setVideoId] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [className, setClassName] = useState('all');
  const [issueStatus, setIssueStatus] = useState('all');

  const [detectionCount, setDetectionCount] = useState(null);
  const [issueCount, setIssueCount] = useState(null);
  const [downloading, setDownloading] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      videosApi.list({ limit: 100 }, controller.signal),
      systemApi.modelInfo(controller.signal),
      dashboardApi.stats(controller.signal),
    ])
      .then(([videoData, info, statsData]) => {
        if (controller.signal.aborted) return;
        setVideos(videoData.items || []);
        setModelInfo(info);
        setStats(statsData);
      })
      .catch((err) => {
        if (err.name !== 'AbortError') setError(err.message || 'Could not load report options.');
      });
    return () => controller.abort();
  }, []);

  const detectionParams = useMemo(
    () => ({
      video_id: videoId === 'all' ? undefined : videoId,
      severity: severity === 'all' ? undefined : severity,
      class_name: className === 'all' ? undefined : className,
    }),
    [videoId, severity, className]
  );

  useEffect(() => {
    const controller = new AbortController();
    setDetectionCount(null);
    detectionsApi
      .list({ ...detectionParams, limit: 1 }, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setDetectionCount(data.total ?? 0);
      })
      .catch(() => {
        if (!controller.signal.aborted) setDetectionCount(null);
      });
    return () => controller.abort();
  }, [detectionParams]);

  useEffect(() => {
    const controller = new AbortController();
    setIssueCount(null);
    issuesApi
      .list({ issue_status: issueStatus === 'all' ? undefined : issueStatus, limit: 1 }, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setIssueCount(data.total ?? 0);
      })
      .catch(() => {
        if (!controller.signal.aborted) setIssueCount(null);
      });
    return () => controller.abort();
  }, [issueStatus]);

  const runDownload = useCallback(async (key, path, fallbackName) => {
    setDownloading(key);
    setError('');
    setMessage('');
    try {
      const result = await downloadReport(path, fallbackName);
      setMessage(`Downloaded ${result.filename} (${formatBytes(result.size)}).`);
    } catch (err) {
      setError(err.message || 'Report download failed.');
    } finally {
      setDownloading('');
    }
  }, []);

  const classOptions = modelInfo?.supported_classes?.length
    ? modelInfo.supported_classes
    : modelInfo?.configured_classes || [];

  return (
    <div className="page-stack">
      {message && <SuccessBanner onDismiss={() => setMessage('')}>{message}</SuccessBanner>}
      {error && <ErrorBanner message={error} onDismiss={() => setError('')} />}

      <div className="reports-overview">
        <div className="report-summary-card">
          <span className="report-summary-label">Detections in database</span>
          <span className="report-summary-value">{stats ? stats.total_detections : '—'}</span>
        </div>
        <div className="report-summary-card">
          <span className="report-summary-label">Issues in database</span>
          <span className="report-summary-value">{stats ? stats.total_issues : '—'}</span>
        </div>
        <div className="report-summary-card">
          <span className="report-summary-label">Videos analysed</span>
          <span className="report-summary-value">{stats ? `${stats.completed_videos} / ${stats.total_videos}` : '—'}</span>
        </div>
        <div className="report-summary-card">
          <span className="report-summary-label">GPS-located detections</span>
          <span className="report-summary-value">{stats ? stats.located_detections : '—'}</span>
        </div>
      </div>

      <div className="reports-grid">
        <section className="card report-card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Detection report</h2>
              <p className="card-note">Every persisted detection with geometry, severity, GPS status and issue linkage</p>
            </div>
            <span className="badge badge-count">
              {detectionCount === null ? '…' : `${detectionCount} matching`}
            </span>
          </div>
          <div className="card-body">
            <div className="form-group">
              <label className="form-label" htmlFor="report-video">
                Video
              </label>
              <select
                id="report-video"
                className="form-select"
                value={videoId}
                onChange={(event) => setVideoId(event.target.value)}
              >
                <option value="all">All videos</option>
                {videos.map((video) => (
                  <option key={video.id} value={String(video.id)}>
                    #{video.id} · {video.original_filename} · {video.processing_status}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-row">
              <div className="form-group">
                <label className="form-label" htmlFor="report-severity">
                  Severity
                </label>
                <select
                  id="report-severity"
                  className="form-select"
                  value={severity}
                  onChange={(event) => setSeverity(event.target.value)}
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
                <label className="form-label" htmlFor="report-class">
                  Defect class
                </label>
                <select
                  id="report-class"
                  className="form-select"
                  value={className}
                  onChange={(event) => setClassName(event.target.value)}
                >
                  <option value="all">All classes</option>
                  {classOptions.map((item) => (
                    <option key={item.name} value={item.name}>
                      {item.display_name || titleCase(item.name)}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="report-download-row">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() =>
                  runDownload('detections-csv', reportPaths.detectionsCsv(detectionParams), 'urbaneye_detections.csv')
                }
                disabled={Boolean(downloading)}
              >
                {downloading === 'detections-csv' ? (
                  <>
                    <Spinner light small /> Preparing CSV…
                  </>
                ) : (
                  'Download detections CSV'
                )}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() =>
                  runDownload('detections-json', reportPaths.detectionsJson(detectionParams), 'urbaneye_detections.json')
                }
                disabled={Boolean(downloading)}
              >
                {downloading === 'detections-json' ? (
                  <>
                    <Spinner small /> Preparing JSON…
                  </>
                ) : (
                  'Download detections JSON'
                )}
              </button>
            </div>

            <div className="report-fields">
              <h3 className="subheading">Included fields</h3>
              <ul className="report-field-list">
                {DETECTION_FIELDS.map((field) => (
                  <li key={field}>{field}</li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section className="card report-card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Issue report</h2>
              <p className="card-note">Municipal workflow export with department assignment and status history fields</p>
            </div>
            <span className="badge badge-count">{issueCount === null ? '…' : `${issueCount} matching`}</span>
          </div>
          <div className="card-body">
            <div className="form-group">
              <label className="form-label" htmlFor="report-issue-status">
                Issue status
              </label>
              <select
                id="report-issue-status"
                className="form-select"
                value={issueStatus}
                onChange={(event) => setIssueStatus(event.target.value)}
              >
                <option value="all">All statuses</option>
                {ISSUE_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {titleCase(status)}
                  </option>
                ))}
              </select>
            </div>

            <div className="report-download-row">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() =>
                  runDownload(
                    'issues-csv',
                    reportPaths.issuesCsv({ issue_status: issueStatus === 'all' ? undefined : issueStatus }),
                    'urbaneye_issues.csv'
                  )
                }
                disabled={Boolean(downloading)}
              >
                {downloading === 'issues-csv' ? (
                  <>
                    <Spinner light small /> Preparing CSV…
                  </>
                ) : (
                  'Download issues CSV'
                )}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() =>
                  runDownload(
                    'issues-json',
                    reportPaths.issuesJson({ issue_status: issueStatus === 'all' ? undefined : issueStatus }),
                    'urbaneye_issues.json'
                  )
                }
                disabled={Boolean(downloading)}
              >
                {downloading === 'issues-json' ? (
                  <>
                    <Spinner small /> Preparing JSON…
                  </>
                ) : (
                  'Download issues JSON'
                )}
              </button>
            </div>

            <div className="report-fields">
              <h3 className="subheading">Issue export contents</h3>
              <ul className="report-field-list">
                <li>Issue ID, detection ID & code</li>
                <li>Class, severity, frame timestamp</li>
                <li>Coordinates & location status</li>
                <li>Issue status (open → assigned → in progress → resolved)</li>
                <li>Department ID & name</li>
                <li>Created & updated timestamps (UTC)</li>
                <li>JSON exports also embed the full detection record per issue</li>
              </ul>
            </div>
          </div>
        </section>
      </div>

      <div className="alert alert-info">
        <div className="alert-content">
          Reports are generated live from MySQL rows. Detections without GPS still appear in detection reports with an
          empty latitude/longitude and <code>location_status = unavailable</code>; they are never assigned placeholder
          coordinates. Categories not supported by the trained model (waterlogging, missing zebra crossing, road
          obstruction) do not appear as detections or columns with fabricated values.
        </div>
      </div>
    </div>
  );
}
