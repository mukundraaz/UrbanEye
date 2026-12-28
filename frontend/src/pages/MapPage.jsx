import L from 'leaflet';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { MapContainer, Marker, Popup, TileLayer, useMap } from 'react-leaflet';
import { Link, useSearchParams } from 'react-router-dom';
import DetectionDetailModal from '../components/DetectionDetailModal.jsx';
import {
  ErrorBanner,
  IssueStatusBadge,
  LoadingBlock,
  LocationBadge,
  SeverityBadge,
} from '../components/ui.jsx';
import {
  SEVERITY_COLORS,
  SEVERITY_ORDER,
  formatCoord,
  formatDateTime,
  locationStatusLabel,
  mapApi,
  systemApi,
  titleCase,
} from '../services/api.js';

// Neutral country-level view used only before any markers exist. It is NOT a
// marker position and no detection is ever placed here automatically.
const DEFAULT_CENTER = [21.5, 79.0];
const DEFAULT_ZOOM = 5;

const CATEGORY_LABELS = {
  pothole: 'Pothole',
  road_damage: 'Road Damage (Cracks)',
};

function makeMarkerIcon(severity, highlighted = false) {
  const color = SEVERITY_COLORS[severity] || '#5b6b82';
  return L.divIcon({
    className: 'urbaneye-marker',
    html: `<span class="marker-pin${highlighted ? ' marker-pin-highlight' : ''}" style="--pin-color:${color}"><span class="marker-pin-dot"></span></span>`,
    iconSize: [32, 40],
    iconAnchor: [16, 38],
    popupAnchor: [0, -34],
  });
}

function MapController({ items, focusDetectionId }) {
  const map = useMap();
  const signature = items
    .map((item) => `${item.id}:${Number(item.latitude).toFixed(6)}:${Number(item.longitude).toFixed(6)}`)
    .join('|');

  useEffect(() => {
    if (!items.length) return;
    if (focusDetectionId) {
      const focus = items.find((item) => item.id === focusDetectionId);
      if (focus) {
        map.setView([focus.latitude, focus.longitude], 17, { animate: true });
        return;
      }
    }
    const bounds = L.latLngBounds(items.map((item) => [item.latitude, item.longitude]));
    map.fitBounds(bounds, { padding: [48, 48], maxZoom: 16, animate: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature, focusDetectionId, map]);

  return null;
}

export default function MapPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const detectionParam = searchParams.get('detection');
  const focusDetectionId = detectionParam ? Number(detectionParam) : null;

  const [modelInfo, setModelInfo] = useState(null);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [category, setCategory] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [className, setClassName] = useState('all');
  const [detailId, setDetailId] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    systemApi
      .modelInfo(controller.signal)
      .then((info) => setModelInfo(info))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    mapApi
      .detections({ category, severity, class_name: className }, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setItems(data.items || []);
      })
      .catch((err) => {
        if (err.name === 'AbortError') return;
        setError(err.message || 'Could not load map detections.');
        setItems([]);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [category, severity, className, refreshTick]);

  // Deep link: /map?detection=123 opens that detection's detail dialog.
  useEffect(() => {
    if (focusDetectionId && items.some((item) => item.id === focusDetectionId)) {
      setDetailId(focusDetectionId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusDetectionId]);

  const classOptions = useMemo(() => {
    if (modelInfo?.supported_classes?.length) return modelInfo.supported_classes;
    return (modelInfo?.configured_classes || []).map((item) => ({
      name: item.name,
      display_name: item.display_name,
    }));
  }, [modelInfo]);

  const categories = useMemo(() => {
    const keys = modelInfo?.model_supported_categories || ['pothole', 'road_damage'];
    return keys.map((key) => ({ key, label: CATEGORY_LABELS[key] || titleCase(key) }));
  }, [modelInfo]);

  const iconCache = useMemo(() => {
    const cache = {};
    SEVERITY_ORDER.forEach((level) => {
      cache[level] = makeMarkerIcon(level, false);
    });
    cache.unknown = makeMarkerIcon('unknown', false);
    return cache;
  }, []);

  const filtersActive = category !== 'all' || severity !== 'all' || className !== 'all';

  const clearFilters = useCallback(() => {
    setCategory('all');
    setSeverity('all');
    setClassName('all');
  }, []);

  const closeDetail = useCallback(() => {
    setDetailId(null);
    if (searchParams.get('detection')) {
      setSearchParams(
        (previous) => {
          const next = new URLSearchParams(previous);
          next.delete('detection');
          return next;
        },
        { replace: true }
      );
    }
  }, [searchParams, setSearchParams]);

  const boundsLabel =
    items.length > 0
      ? `${Math.min(...items.map((i) => i.latitude)).toFixed(4)}, ${Math.min(...items.map((i) => i.longitude)).toFixed(4)} → ${Math.max(...items.map((i) => i.latitude)).toFixed(4)}, ${Math.max(...items.map((i) => i.longitude)).toFixed(4)}`
      : '—';

  return (
    <div className="map-layout">
      <aside className="map-sidebar">
        <section className="card">
          <div className="card-header">
            <h2 className="card-title">Map filters</h2>
          </div>
          <div className="card-body">
            <div className="form-group">
              <label className="form-label" htmlFor="map-category">
                Category
              </label>
              <select
                id="map-category"
                className="form-select"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              >
                <option value="all">All supported categories</option>
                {categories.map((item) => (
                  <option key={item.key} value={item.key}>
                    {item.label}
                  </option>
                ))}
              </select>
              <p className="form-hint">Only categories present in the trained model can be filtered.</p>
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="map-severity">
                Severity
              </label>
              <select
                id="map-severity"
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
              <label className="form-label" htmlFor="map-class">
                Defect class
              </label>
              <select
                id="map-class"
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

            <div className="map-filter-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setRefreshTick((tick) => tick + 1)}
                disabled={loading}
              >
                Refresh
              </button>
              {filtersActive && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearFilters}>
                  Clear filters
                </button>
              )}
            </div>
          </div>
        </section>

        <section className="card">
          <div className="card-header">
            <h2 className="card-title">Mapped detections</h2>
            <span className="badge badge-count">{items.length}</span>
          </div>
          <div className="card-body">
            <p className="helper-text">
              Markers are plotted only for detections with real coordinates from an uploaded GPX track. Detections
              without matched GPS timestamps stay off the map.
            </p>
            <div className="map-bounds">
              <span className="map-bounds-label">Visible coordinate bounds</span>
              <span className="map-bounds-value mono">{boundsLabel}</span>
            </div>
            <div className="map-legend">
              <span className="map-legend-title">Severity colours</span>
              {SEVERITY_ORDER.map((level) => (
                <span className="legend-item" key={level}>
                  <span className="legend-dot" style={{ background: SEVERITY_COLORS[level] }} />
                  {titleCase(level)}
                </span>
              ))}
            </div>
            <div className="map-unsupported">
              Not on this map: {modelInfo?.unsupported_categories?.map((item) => item.label).join(', ') || '—'} (no
              detection class in the trained weights).
            </div>
          </div>
        </section>

        {items.length > 0 && (
          <section className="card map-list-card">
            <div className="card-header">
              <h2 className="card-title">Markers</h2>
            </div>
            <div className="map-marker-list">
              {items.map((item) => (
                <button
                  type="button"
                  className={`map-marker-item${detailId === item.id ? ' active' : ''}`}
                  key={item.id}
                  onClick={() => {
                    setDetailId(item.id);
                    setSearchParams(
                      (previous) => {
                        const next = new URLSearchParams(previous);
                        next.set('detection', String(item.id));
                        return next;
                      },
                      { replace: true }
                    );
                  }}
                >
                  <span
                    className="legend-dot"
                    style={{ background: SEVERITY_COLORS[item.severity] || '#5b6b82' }}
                  />
                  <span className="map-marker-item-main">
                    <strong>{item.display_name || titleCase(item.class_name)}</strong>
                    <span className="mono">
                      {formatCoord(item.latitude)}, {formatCoord(item.longitude)}
                    </span>
                  </span>
                  <SeverityBadge severity={item.severity} />
                </button>
              ))}
            </div>
          </section>
        )}
      </aside>

      <section className="map-main">
        <div className="map-card">
          {error && (
            <div className="map-error">
              <ErrorBanner message={error} onRetry={() => setRefreshTick((tick) => tick + 1)} />
            </div>
          )}

          <MapContainer
            center={DEFAULT_CENTER}
            zoom={DEFAULT_ZOOM}
            minZoom={2}
            scrollWheelZoom
            className="leaflet-map"
          >
            <TileLayer
              attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              maxZoom={19}
            />
            <MapController items={items} focusDetectionId={focusDetectionId} />
            {items.map((item) => (
              <Marker
                key={item.id}
                position={[item.latitude, item.longitude]}
                icon={iconCache[item.severity] || iconCache.unknown}
                eventHandlers={{
                  click: () => setDetailId(item.id),
                }}
              >
                <Popup minWidth={250} maxWidth={300}>
                  <div className="map-popup">
                    {item.annotated_frame_url && (
                      <img
                        className="map-popup-image"
                        src={item.annotated_frame_url}
                        alt={`Annotated frame for ${item.detection_code}`}
                        loading="lazy"
                      />
                    )}
                    <div className="map-popup-title">
                      {item.display_name || titleCase(item.class_name)}
                      <span className="mono">{item.detection_code}</span>
                    </div>
                    <div className="map-popup-badges">
                      <SeverityBadge severity={item.severity} />
                      <LocationBadge status={item.location_status} />
                      {item.issue && <IssueStatusBadge status={item.issue.issue_status} />}
                    </div>
                    <dl className="map-popup-meta">
                      <div>
                        <dt>Confidence</dt>
                        <dd>{(item.confidence * 100).toFixed(1)}%</dd>
                      </div>
                      <div>
                        <dt>Frame time</dt>
                        <dd>{Number(item.frame_timestamp).toFixed(2)} s</dd>
                      </div>
                      <div>
                        <dt>Coordinates</dt>
                        <dd className="mono">
                          {formatCoord(item.latitude)}, {formatCoord(item.longitude)}
                        </dd>
                      </div>
                      <div>
                        <dt>GPS match</dt>
                        <dd>{locationStatusLabel(item.location_status)}</dd>
                      </div>
                      <div>
                        <dt>Issue</dt>
                        <dd>
                          {item.issue
                            ? `${titleCase(item.issue.issue_status)}${item.issue.department_name ? ` · ${item.issue.department_name}` : ''}`
                            : '—'}
                        </dd>
                      </div>
                      <div>
                        <dt>Source</dt>
                        <dd>{item.video_source || `Video #${item.video_id}`}</dd>
                      </div>
                      <div>
                        <dt>Recorded</dt>
                        <dd>{formatDateTime(item.created_at)}</dd>
                      </div>
                    </dl>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm btn-block"
                      onClick={() => setDetailId(item.id)}
                    >
                      Full details &amp; annotated frame
                    </button>
                  </div>
                </Popup>
              </Marker>
            ))}
          </MapContainer>

          {loading && (
            <div className="map-overlay map-overlay-soft">
              <div className="map-loading-pill">
                <span className="spinner spinner-small" /> Loading located detections…
              </div>
            </div>
          )}

          {!loading && !error && items.length === 0 && (
            <div className="map-overlay">
              <div className="map-empty-card">
                <div className="empty-icon" aria-hidden="true">
                  ◈
                </div>
                <h3>{filtersActive ? 'No markers match these filters' : 'No geolocated detections yet'}</h3>
                <p>
                  {filtersActive
                    ? 'Widen or clear the filters to see other mapped detections.'
                    : 'Only detections with real GPX-backed coordinates are plotted. Upload and align a GPX track for an analysed video, and make sure detection timestamps fall inside the GPS time window. No coordinates are ever invented.'}
                </p>
                <div className="map-empty-actions">
                  {filtersActive ? (
                    <button type="button" className="btn btn-primary btn-sm" onClick={clearFilters}>
                      Clear filters
                    </button>
                  ) : (
                    <Link to="/upload" className="btn btn-primary btn-sm">
                      Attach a GPX track
                    </Link>
                  )}
                  <Link to="/results" className="btn btn-secondary btn-sm">
                    View all detections
                  </Link>
                </div>
              </div>
            </div>
          )}
        </div>
        <p className="map-attribution-note">
          Base map © OpenStreetMap contributors. Map data is rendered with Leaflet; markers come only from the
          <code> /api/map/detections </code> endpoint.
        </p>
      </section>

      {detailId && <DetectionDetailModal detectionId={detailId} onClose={closeDetail} />}
    </div>
  );
}
