import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import DetectionDetailModal from '../components/DetectionDetailModal.jsx';
import {
  EmptyState,
  ErrorBanner,
  IssueStatusBadge,
  LoadingBlock,
  LocationBadge,
  Pagination,
  ProgressBar,
  SeverityBadge,
} from '../components/ui.jsx';
import {
  SEVERITY_ORDER,
  analysisApi,
  coordCacheKey,
  detectionsApi,
  formatCoordDisplay,
  formatDateTime,
  formatDuration,
  hasValidCoords,
  locationStatusLabel,
  reverseGeocode,
  systemApi,
  titleCase,
  videosApi,
} from '../services/api.js';

const PAGE_SIZE = 12;

function Thumb({ src, alt }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return (
      <div className="result-thumb-fallback">
        <span>Annotated frame could not be loaded</span>
      </div>
    );
  }
  return <img className="result-image" src={src} alt={alt} loading="lazy" onError={() => setFailed(true)} />;
}

function DetectionCard({ item, placeName, onOpen }) {
  const validCoords = hasValidCoords(item.latitude, item.longitude);
  const locationText = validCoords ? placeName || 'GPS coordinates available' : null;
  return (
    <article className="result-card">
      <button
        type="button"
        className="result-image-button"
        onClick={() => onOpen(item.id)}
        aria-label={`Open details for ${item.detection_code} ${titleCase(item.class_name)}`}
      >
        <Thumb
          src={item.annotated_frame_url}
          alt={`Annotated frame: ${titleCase(item.class_name)} at ${Number(item.frame_timestamp).toFixed(2)} seconds`}
        />
        <span className="result-image-badge">
          <SeverityBadge severity={item.severity} />
        </span>
      </button>
      <div className="result-body">
        <div className="result-head">
          <div>
            <div className="result-class">{item.display_name || titleCase(item.class_name)}</div>
            <div className="result-code mono">
              {item.detection_code} · video #{item.video_id}
            </div>
          </div>
          <div className="result-confidence">{(item.confidence * 100).toFixed(0)}%</div>
        </div>

        <dl className="result-meta">
          <div>
            <dt>Frame time</dt>
            <dd>{Number(item.frame_timestamp).toFixed(2)} s</dd>
          </div>
          <div>
            <dt>Bounding box</dt>
            <dd className="mono">
              {Math.round(item.bbox.x1)}, {Math.round(item.bbox.y1)} → {Math.round(item.bbox.x2)},{' '}
              {Math.round(item.bbox.y2)}
            </dd>
          </div>
          <div>
            <dt>Location</dt>
            <dd className={validCoords ? 'truncate' : undefined} title={locationText || undefined}>
              {validCoords ? locationText : <LocationBadge status={item.location_status} />}
            </dd>
          </div>
          <div>
            <dt>Coordinates</dt>
            <dd className="mono">{formatCoordDisplay(item.latitude, item.longitude)}</dd>
          </div>
          <div>
            <dt>Issue</dt>
            <dd>{item.issue ? <IssueStatusBadge status={item.issue.issue_status} /> : '—'}</dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd className="truncate" title={item.video_source || ''}>
              {item.video_source || '—'}
            </dd>
          </div>
        </dl>

        <button type="button" className="btn btn-secondary btn-sm btn-block" onClick={() => onOpen(item.id)}>
          View annotated frame &amp; all fields
        </button>
      </div>
    </article>
  );
}

export default function ResultsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const videoParam = searchParams.get('video');
  const detectionParam = searchParams.get('detection');
  const selectedVideo = videoParam || 'all';

  const [videos, setVideos] = useState([]);
  const [modelInfo, setModelInfo] = useState(null);
  const [items, setItems] = useState([]);
  const [placeNames, setPlaceNames] = useState({});
  const [total, setTotal] = useState(0);
  const [videoStatus, setVideoStatus] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [severity, setSeverity] = useState('all');
  const [className, setClassName] = useState('all');
  const [locationStatus, setLocationStatus] = useState('all');
  const [skip, setSkip] = useState(0);
  const [refreshTick, setRefreshTick] = useState(0);

  const loadVideos = useCallback(async (signal) => {
    try {
      const [videoData, info] = await Promise.all([
        videosApi.list({ limit: 100 }, signal),
        systemApi.modelInfo(signal),
      ]);
      if (signal?.aborted) return;
      setVideos(videoData.items || []);
      setModelInfo(info);
    } catch (err) {
      if (err.name !== 'AbortError') setError((current) => current || err.message);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadVideos(controller.signal);
    return () => controller.abort();
  }, [loadVideos]);

  useEffect(() => {
    const controller = new AbortController();
    async function loadDetections() {
      setLoading(true);
      setError('');
      try {
        if (selectedVideo === 'all') {
          const data = await detectionsApi.list(
            {
              severity,
              class_name: className,
              location_status: locationStatus,
              skip,
              limit: PAGE_SIZE,
            },
            controller.signal
          );
          if (controller.signal.aborted) return;
          setItems(data.items || []);
          setTotal(data.total || 0);
          setVideoStatus(null);
        } else {
          const videoId = Number(selectedVideo);
          const data = await analysisApi.results(videoId, controller.signal);
          if (controller.signal.aborted) return;
          setVideoStatus({
            processing_status: data.processing_status,
            processing_progress: data.processing_progress,
            error_message: data.error_message,
            detection_count: data.detection_count,
          });
          const filtered = (data.items || []).filter((item) => {
            if (severity !== 'all' && item.severity !== severity) return false;
            if (className !== 'all' && item.class_name !== className) return false;
            if (locationStatus !== 'all' && item.location_status !== locationStatus) return false;
            return true;
          });
          setItems(filtered);
          setTotal(filtered.length);
        }
      } catch (err) {
        if (err.name === 'AbortError') return;
        setError(err.message || 'Could not load detection results.');
        setItems([]);
        setTotal(0);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    loadDetections();
    return () => controller.abort();
  }, [selectedVideo, severity, className, locationStatus, skip, refreshTick]);

  // Reverse-geocode unique coordinate pairs once per page of detections.
  useEffect(() => {
    const uniquePairs = new Map();
    items.forEach((item) => {
      const key = coordCacheKey(item.latitude, item.longitude);
      if (key && !uniquePairs.has(key)) {
        uniquePairs.set(key, [Number(item.latitude), Number(item.longitude)]);
      }
    });
    if (uniquePairs.size === 0) return undefined;

    const controller = new AbortController();
    Promise.all(
      Array.from(uniquePairs.entries()).map(async ([key, [lat, lon]]) => {
        const name = await reverseGeocode(lat, lon, controller.signal);
        return [key, name];
      })
    ).then((entries) => {
      if (controller.signal.aborted) return;
      setPlaceNames((prev) => {
        const next = { ...prev };
        let changed = false;
        entries.forEach(([key, name]) => {
          if (name && next[key] !== name) {
            next[key] = name;
            changed = true;
          }
        });
        return changed ? next : prev;
      });
    });
    return () => controller.abort();
  }, [items]);

  // Poll a specific video while its analysis is still running.
  const activeStatus = videoStatus?.processing_status;
  useEffect(() => {
    if (selectedVideo === 'all') return undefined;
    if (activeStatus !== 'queued' && activeStatus !== 'processing') return undefined;
    const timer = setTimeout(() => setRefreshTick((tick) => tick + 1), 2000);
    return () => clearTimeout(timer);
  }, [selectedVideo, activeStatus, refreshTick]);

  const selectedVideoInfo = useMemo(
    () => videos.find((video) => String(video.id) === String(selectedVideo)) || null,
    [videos, selectedVideo]
  );

  const classOptions = useMemo(() => {
    if (modelInfo?.supported_classes?.length) return modelInfo.supported_classes;
    return (modelInfo?.configured_classes || []).map((item) => ({ name: item.name, display_name: item.display_name }));
  }, [modelInfo]);

  function changeVideo(value) {
    setSkip(0);
    const next = new URLSearchParams();
    if (value !== 'all') next.set('video', value);
    setSearchParams(next, { replace: true });
  }

  function clearFilters() {
    setSeverity('all');
    setClassName('all');
    setLocationStatus('all');
    setSkip(0);
  }

  function openDetail(detectionId) {
    setSearchParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        next.set('detection', String(detectionId));
        return next;
      },
      { replace: true }
    );
  }

  function closeDetail() {
    setSearchParams(
      (previous) => {
        const next = new URLSearchParams(previous);
        next.delete('detection');
        return next;
      },
      { replace: true }
    );
  }

  function retry() {
    loadVideos();
    setRefreshTick((tick) => tick + 1);
  }

  const filtersActive = severity !== 'all' || className !== 'all' || locationStatus !== 'all';
  const completedVideos = videos.filter((video) => video.processing_status === 'completed');
  const showAllEmpty = selectedVideo === 'all' && total === 0 && !filtersActive && !loading;

  return (
    <div className="page-stack">
      <section className="card filter-card">
        <div className="card-body">
          <div className="results-toolbar">
            <div className="form-group filter-grow">
              <label className="form-label" htmlFor="results-video">
                Video
              </label>
              <select
                id="results-video"
                className="form-select"
                value={selectedVideo}
                onChange={(event) => changeVideo(event.target.value)}
              >
                <option value="all">All videos ({videos.length})</option>
                {videos.map((video) => (
                  <option key={video.id} value={String(video.id)}>
                    #{video.id} · {video.original_filename} · {video.processing_status} · {video.detection_count} det.
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="results-severity">
                Severity
              </label>
              <select
                id="results-severity"
                className="form-select"
                value={severity}
                onChange={(event) => {
                  setSeverity(event.target.value);
                  setSkip(0);
                }}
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
              <label className="form-label" htmlFor="results-class">
                Defect class
              </label>
              <select
                id="results-class"
                className="form-select"
                value={className}
                onChange={(event) => {
                  setClassName(event.target.value);
                  setSkip(0);
                }}
              >
                <option value="all">All classes</option>
                {classOptions.map((item) => (
                  <option key={item.name} value={item.name}>
                    {item.display_name || titleCase(item.name)}
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="results-location">
                GPS status
              </label>
              <select
                id="results-location"
                className="form-select"
                value={locationStatus}
                onChange={(event) => {
                  setLocationStatus(event.target.value);
                  setSkip(0);
                }}
              >
                <option value="all">Any location status</option>
                <option value="gps_exact">GPS exact</option>
                <option value="gps_interpolated">GPS interpolated</option>
                <option value="manual">Manual location</option>
                <option value="unavailable">No GPS</option>
              </select>
            </div>
            <div className="filter-actions">
              <button type="button" className="btn btn-secondary btn-sm" onClick={retry}>
                Refresh
              </button>
              {filtersActive && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearFilters}>
                  Clear filters
                </button>
              )}
            </div>
          </div>
        </div>
      </section>

      {selectedVideo !== 'all' && (
        <section className="card video-summary-card">
          <div className="card-body">
            {selectedVideoInfo ? (
              <div className="video-summary-head">
                <div>
                  <h2 className="video-summary-title">
                    <span className="mono">#{selectedVideoInfo.id}</span> {selectedVideoInfo.original_filename}
                  </h2>
                  <div className="video-meta">
                    <span>Uploaded {formatDateTime(selectedVideoInfo.upload_time)}</span>
                    <span>{formatDuration(selectedVideoInfo.duration)}</span>
                    <span>{selectedVideoInfo.fps ? `${Number(selectedVideoInfo.fps).toFixed(2)} fps` : 'FPS unknown'}</span>
                    <span>
                      {selectedVideoInfo.width} × {selectedVideoInfo.height}
                    </span>
                    <span>{selectedVideoInfo.detection_count} detection(s)</span>
                    <span>{selectedVideoInfo.gps_record_count} GPS point(s)</span>
                  </div>
                </div>
                <div className="video-summary-actions">
                  <Link to="/upload" className="btn btn-secondary btn-sm">
                    Manage analysis / GPX
                  </Link>
                </div>
              </div>
            ) : (
              <LoadingBlock label="Loading video…" />
            )}

            {videoStatus && videoStatus.processing_status !== 'completed' && (
              <div className="video-status-panel">
                {videoStatus.processing_status === 'failed' ? (
                  <div className="alert alert-error" role="alert">
                    <div className="alert-content">
                      <strong>Analysis failed:</strong> {videoStatus.error_message || 'Unknown error.'}
                    </div>
                  </div>
                ) : (
                  <>
                    <ProgressBar
                      value={videoStatus.processing_progress}
                      label={`This video is ${videoStatus.processing_status}. Results will refresh automatically…`}
                    />
                  </>
                )}
              </div>
            )}
            {showAllEmpty && completedVideos.length === 0 && (
              <p className="helper-text">
                No video has completed analysis yet. Open <Link to="/upload">Video Upload</Link> to upload footage and
                start the trained model.
              </p>
            )}
          </div>
        </section>
      )}

      {error && <ErrorBanner message={error} onRetry={retry} />}

      <div className="results-count-bar">
        <span>
          Showing <strong>{items.length}</strong> of <strong>{total}</strong> detection(s)
          {filtersActive ? ' matching the active filters' : ''}
          {selectedVideo === 'all' ? ' · newest first' : ' · chronological'}
        </span>
      </div>

      {loading && items.length === 0 ? (
        <LoadingBlock label="Loading detection results…" />
      ) : items.length === 0 ? (
        error ? null : selectedVideo === 'all' && completedVideos.length === 0 && !filtersActive ? (
          <EmptyState
            icon="▣"
            title="No analysed videos yet"
            action={
              <Link to="/upload" className="btn btn-primary">
                Upload road footage
              </Link>
            }
          >
            Detection results appear here after a video has been uploaded and processed by the trained YOLOv8 model.
          </EmptyState>
        ) : filtersActive ? (
          <EmptyState
            icon="⌕"
            title="No detections match these filters"
            action={
              <button type="button" className="btn btn-secondary" onClick={clearFilters}>
                Clear filters
              </button>
            }
          >
            Try a different severity, class or GPS status.
          </EmptyState>
        ) : selectedVideo !== 'all' && videoStatus && videoStatus.processing_status !== 'completed' ? (
          <EmptyState icon="◌" title="Results are not ready yet">
            This video has not completed analysis. Check its status on the Video Upload page.
          </EmptyState>
        ) : (
          <EmptyState icon="✓" title="No road defects detected">
            {selectedVideo === 'all'
              ? 'The analysed videos contain no detections in the sampled frames.'
              : 'The model did not find any supported road defects in the sampled frames of this video. No detections have been fabricated.'}
          </EmptyState>
        )
      ) : (
        <>
          <div className="results-grid">
            {items.map((item) => {
              const key = coordCacheKey(item.latitude, item.longitude);
              return (
                <DetectionCard
                  key={item.id}
                  item={item}
                  placeName={key ? placeNames[key] : undefined}
                  onOpen={openDetail}
                />
              );
            })}
          </div>
          {selectedVideo === 'all' && (
            <Pagination skip={skip} limit={PAGE_SIZE} total={total} onChange={setSkip} />
          )}
        </>
      )}

      {detectionParam && <DetectionDetailModal detectionId={Number(detectionParam)} onClose={closeDetail} />}
    </div>
  );
}
