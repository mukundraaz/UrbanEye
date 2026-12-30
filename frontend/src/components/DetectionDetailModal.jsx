import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ErrorBanner,
  IssueStatusBadge,
  LoadingBlock,
  LocationBadge,
  Modal,
  SeverityBadge,
} from './ui.jsx';
import {
  detectionsApi,
  formatCoordDisplay,
  formatDateTime,
  hasValidCoords,
  locationStatusLabel,
  reverseGeocode,
  titleCase,
} from '../services/api.js';

function DetailRow({ label, children, mono = false }) {
  return (
    <div className="detail-row">
      <dt>{label}</dt>
      <dd className={mono ? 'mono' : undefined}>{children}</dd>
    </div>
  );
}

export default function DetectionDetailModal({ detectionId, onClose }) {
  const [detection, setDetection] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [imageFailed, setImageFailed] = useState(false);
  const [placeName, setPlaceName] = useState(null);

  const load = useCallback(
    async (signal) => {
      setLoading(true);
      setError('');
      try {
        const data = await detectionsApi.get(detectionId, signal);
        if (!signal?.aborted) {
          setDetection(data);
          setImageFailed(false);
        }
      } catch (err) {
        if (err.name === 'AbortError') return;
        setError(err.message || 'Could not load detection details.');
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [detectionId]
  );

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  useEffect(() => {
    if (!detection || !hasValidCoords(detection.latitude, detection.longitude)) {
      setPlaceName(null);
      return undefined;
    }
    const controller = new AbortController();
    reverseGeocode(detection.latitude, detection.longitude, controller.signal).then((name) => {
      if (!controller.signal.aborted) setPlaceName(name);
    });
    return () => controller.abort();
  }, [detection]);

  const title = detection
    ? `${detection.display_name} · ${detection.detection_code}`
    : `Detection #${detectionId}`;

  return (
    <Modal title={title} subtitle={detection ? `Video #${detection.video_id} · ${detection.video_source || ''}` : ''} onClose={onClose} size="xl">
      {loading ? (
        <LoadingBlock label="Loading detection…" />
      ) : error ? (
        <ErrorBanner message={error} onRetry={() => load()} />
      ) : detection ? (
        <div className="detail-layout">
          <div className="detail-visual">
            {imageFailed ? (
              <div className="image-fallback">
                <strong>Annotated frame unavailable</strong>
                <span>The stored evidence image could not be loaded.</span>
              </div>
            ) : (
              <img
                className="detail-image"
                src={detection.annotated_frame_url}
                alt={`Annotated frame showing ${detection.display_name} detected at ${detection.frame_timestamp}s`}
                onError={() => setImageFailed(true)}
              />
            )}
            <p className="helper-text">
              Annotated evidence frame saved by the AI pipeline. Bounding box coordinates are in source video pixels.
            </p>
            <div className="detail-badges">
              <SeverityBadge severity={detection.severity} />
              <LocationBadge
                status={detection.location_status}
                hasCoords={hasValidCoords(detection.latitude, detection.longitude)}
              />
              {detection.issue && <IssueStatusBadge status={detection.issue.issue_status} />}
            </div>
          </div>

          <div className="detail-info">
            <section>
              <h4 className="detail-section-title">Detection</h4>
              <dl className="detail-grid">
                <DetailRow label="Detection code" mono>
                  {detection.detection_code}
                </DetailRow>
                <DetailRow label="Database ID" mono>
                  {detection.id}
                </DetailRow>
                <DetailRow label="Class">{titleCase(detection.class_name)}</DetailRow>
                <DetailRow label="Class key" mono>
                  {detection.class_name}
                </DetailRow>
                <DetailRow label="Category">{titleCase(detection.category)}</DetailRow>
                <DetailRow label="Confidence">{(detection.confidence * 100).toFixed(1)}%</DetailRow>
                <DetailRow label="Severity">
                  <SeverityBadge severity={detection.severity} />
                </DetailRow>
                <DetailRow label="Severity source">Rule-based module (not YOLO)</DetailRow>
              </dl>
            </section>

            <section>
              <h4 className="detail-section-title">Frame &amp; bounding box</h4>
              <dl className="detail-grid">
                <DetailRow label="Frame timestamp">{Number(detection.frame_timestamp).toFixed(3)} s</DetailRow>
                <DetailRow label="Frame index">{detection.frame_index ?? '—'}</DetailRow>
                <DetailRow label="bbox x1 / y1" mono>
                  {Number(detection.bbox.x1).toFixed(1)} / {Number(detection.bbox.y1).toFixed(1)}
                </DetailRow>
                <DetailRow label="bbox x2 / y2" mono>
                  {Number(detection.bbox.x2).toFixed(1)} / {Number(detection.bbox.y2).toFixed(1)}
                </DetailRow>
                <DetailRow label="Annotated frame path" mono>
                  {detection.annotated_frame_path}
                </DetailRow>
                <DetailRow label="Detected at">{formatDateTime(detection.created_at)}</DetailRow>
              </dl>
            </section>

            <section>
              <h4 className="detail-section-title">Location</h4>
              <dl className="detail-grid">
                <DetailRow label="Location">
                  {hasValidCoords(detection.latitude, detection.longitude)
                    ? placeName || 'GPS coordinates available'
                    : 'No GPS'}
                </DetailRow>
                <DetailRow label="Coordinates" mono>
                  {formatCoordDisplay(detection.latitude, detection.longitude)}
                </DetailRow>
                <DetailRow label="Latitude" mono>
                  {hasValidCoords(detection.latitude, detection.longitude)
                    ? Number(Number(detection.latitude).toFixed(6))
                    : '—'}
                </DetailRow>
                <DetailRow label="Longitude" mono>
                  {hasValidCoords(detection.latitude, detection.longitude)
                    ? Number(Number(detection.longitude).toFixed(6))
                    : '—'}
                </DetailRow>
                <DetailRow label="Location status">
                  <LocationBadge
                    status={detection.location_status}
                    hasCoords={hasValidCoords(detection.latitude, detection.longitude)}
                  />
                </DetailRow>
                <DetailRow label="Status meaning">{locationStatusLabel(detection.location_status)}</DetailRow>
                <DetailRow label="GPS timestamp (UTC)">
                  {detection.gps_timestamp ? formatDateTime(detection.gps_timestamp) : '—'}
                </DetailRow>
              </dl>
              {detection.location_status === 'unavailable' &&
                !hasValidCoords(detection.latitude, detection.longitude) && (
                  <p className="helper-text">
                    No GPS coordinates or GPX track were attached to this video, so the detection is excluded from the
                    map.
                  </p>
                )}
            </section>

            <section>
              <h4 className="detail-section-title">Source &amp; issue</h4>
              <dl className="detail-grid">
                <DetailRow label="Video ID" mono>
                  {detection.video_id}
                </DetailRow>
                <DetailRow label="Source file">{detection.video_source || '—'}</DetailRow>
                <DetailRow label="Issue ID" mono>
                  {detection.issue ? detection.issue.id : '—'}
                </DetailRow>
                <DetailRow label="Issue status">
                  {detection.issue ? <IssueStatusBadge status={detection.issue.issue_status} /> : '—'}
                </DetailRow>
                <DetailRow label="Department">{detection.issue?.department_name || 'Unassigned'}</DetailRow>
                <DetailRow label="Issue updated">{formatDateTime(detection.issue?.updated_at)}</DetailRow>
              </dl>
            </section>

            <div className="detail-actions">
              <Link to={`/issues?detection=${detection.id}`} className="btn btn-secondary btn-sm">
                Open in issue management →
              </Link>
              {detection.latitude !== null && detection.longitude !== null && (
                <Link to={`/map?detection=${detection.id}`} className="btn btn-secondary btn-sm">
                  Show on map →
                </Link>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </Modal>
  );
}
