import L from 'leaflet';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { MapContainer, Marker, Popup, TileLayer, useMap } from 'react-leaflet';
import { Link, useSearchParams } from 'react-router-dom';
import DetectionDetailModal from '../components/DetectionDetailModal.jsx';
import GpsUploadModal from '../components/GpsUploadModal.jsx';
import {
  ErrorBanner,
  LoadingBlock,
  LocationBadge,
  Modal,
  SeverityBadge,
  Spinner,
} from '../components/ui.jsx';
import {
  SEVERITY_COLORS,
  SEVERITY_ORDER,
  formatCoord,
  formatDateTime,
  gpsApi,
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

const FALLBACK_CLASSES = [
  { name: 'longitudinal_crack', display_name: 'Longitudinal Crack' },
  { name: 'transverse_crack', display_name: 'Transverse Crack' },
  { name: 'alligator_crack', display_name: 'Alligator Crack' },
  { name: 'pothole', display_name: 'Pothole' },
];

function makeMarkerIcon(severity) {
  const color = SEVERITY_COLORS[severity] || '#5b6b82';
  return L.divIcon({
    className: 'urbaneye-marker',
    html: `<span class="marker-pin" style="--pin-color:${color}"><span class="marker-pin-dot"></span></span>`,
    iconSize: [32, 40],
    iconAnchor: [16, 38],
    popupAnchor: [0, -34],
  });
}

function makeGroupedMarkerIcon(severity, count) {
  const color = SEVERITY_COLORS[severity] || '#5b6b82';
  return L.divIcon({
    className: 'urbaneye-marker',
    html: `<span class="marker-pin marker-pin-group" style="--pin-color:${color}"><span class="marker-pin-count">${count}</span></span>`,
    iconSize: [34, 42],
    iconAnchor: [17, 40],
    popupAnchor: [0, -36],
  });
}

function groupDetectionsByCoords(items) {
  const groups = new Map();
  items.forEach((item) => {
    const key = `${item.latitude.toFixed(6)},${item.longitude.toFixed(6)}`;
    let group = groups.get(key);
    if (!group) {
      group = {
        key,
        latitude: item.latitude,
        longitude: item.longitude,
        items: [],
        maxSeverity: item.severity || 'unknown',
      };
      groups.set(key, group);
    }
    group.items.push(item);
    if (SEVERITY_ORDER.indexOf(item.severity) > SEVERITY_ORDER.indexOf(group.maxSeverity)) {
      group.maxSeverity = item.severity;
    }
  });
  return Array.from(groups.values());
}

function normalizeItems(raw) {
  // Deduplicate by id and keep only finite, in-range coordinates.
  const unique = new Map();
  (raw || []).forEach((item) => {
    if (!item || item.id === null || item.id === undefined) return;
    const lat = Number(item.latitude);
    const lon = Number(item.longitude);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
    if (lat < -90 || lat > 90 || lon < -180 || lon > 180) return;
    if (!unique.has(item.id)) {
      unique.set(item.id, { ...item, latitude: lat, longitude: lon });
    }
  });
  return Array.from(unique.values());
}

function computeBounds(items) {
  if (!items.length) return null;
  let minLat = Infinity;
  let maxLat = -Infinity;
  let minLon = Infinity;
  let maxLon = -Infinity;
  items.forEach((item) => {
    if (item.latitude < minLat) minLat = item.latitude;
    if (item.latitude > maxLat) maxLat = item.latitude;
    if (item.longitude < minLon) minLon = item.longitude;
    if (item.longitude > maxLon) maxLon = item.longitude;
  });
  return { minLat, maxLat, minLon, maxLon };
}

function MapController({ items, focusDetectionId }) {
  const map = useMap();
  const signature = items
    .map((item) => `${item.id}:${Number(item.latitude).toFixed(6)}:${Number(item.longitude).toFixed(6)}`)
    .join('|');

  useEffect(() => {
    const timer = setTimeout(() => map.invalidateSize(), 60);
    return () => clearTimeout(timer);
  }, [map]);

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
  const parsedDetection = detectionParam ? Number(detectionParam) : null;
  const focusDetectionId = Number.isFinite(parsedDetection) ? parsedDetection : null;

  const [modelInfo, setModelInfo] = useState(null);
  const [items, setItems] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [stats, setStats] = useState(null);
  const [gpsStatus, setGpsStatus] = useState(null);
  const [category, setCategory] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [className, setClassName] = useState('all');
  const [detailId, setDetailId] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [pickerOpen, setPickerOpen] = useState(false);
  const [gpsVideo, setGpsVideo] = useState(null);
  const [toast, setToast] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    systemApi
      .modelInfo(controller.signal)
      .then((info) => setModelInfo(info))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  // Fetch all geolocated detections once; filters are applied locally so
  // changing a filter never triggers another network request.
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setError('');
    if (refreshTick === 0 && !loaded) {
      setLoading(true);
    } else {
      setRefreshing(true);
    }

    mapApi
      .detections({}, controller.signal)
      .then((data) => {
        if (!active) return;
        setItems(normalizeItems(data?.items));
        setLoaded(true);
      })
      .catch((err) => {
        if (err.name === 'AbortError' || !active) return;
        setError(err.message || 'Could not load map detections.');
      })
      .finally(() => {
        if (!active) return;
        setLoading(false);
        setRefreshing(false);
      });

    mapApi
      .statistics(controller.signal)
      .then((data) => {
        if (active) setStats(data);
      })
      .catch(() => {});

    gpsApi
      .status({}, controller.signal)
      .then((data) => {
        if (active) setGpsStatus(data);
      })
      .catch(() => {});

    return () => {
      active = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshTick]);

  // Deep link: /map?detection=123 opens that detection's detail dialog.
  useEffect(() => {
    if (!focusDetectionId) return;
    if (items.some((item) => item.id === focusDetectionId)) {
      setDetailId(focusDetectionId);
    }
  }, [focusDetectionId, items]);

  const classOptions = useMemo(() => {
    const configured = modelInfo?.supported_classes?.length
      ? modelInfo.supported_classes
      : (modelInfo?.configured_classes || []);
    const merged = configured.length ? [...configured] : [...FALLBACK_CLASSES];
    const known = new Set(merged.map((item) => item.name));
    items.forEach((item) => {
      const name = item.detection_class || item.class_name;
      if (name && !known.has(name)) {
        known.add(name);
        merged.push({ name, display_name: item.display_name || titleCase(name) });
      }
    });
    return merged;
  }, [modelInfo, items]);

  const categories = useMemo(() => {
    const keys = new Set(modelInfo?.model_supported_categories || ['pothole', 'road_damage']);
    items.forEach((item) => {
      if (item.category) keys.add(item.category);
    });
    return Array.from(keys).map((key) => ({ key, label: CATEGORY_LABELS[key] || titleCase(key) }));
  }, [modelInfo, items]);

  const iconCache = useMemo(() => {
    const cache = {};
    SEVERITY_ORDER.forEach((level) => {
      cache[level] = makeMarkerIcon(level);
    });
    cache.unknown = makeMarkerIcon('unknown');
    return cache;
  }, []);

  const filteredItems = useMemo(
    () =>
      items.filter((item) => {
        if (category !== 'all' && item.category !== category) return false;
        if (severity !== 'all' && item.severity !== severity) return false;
        if (className !== 'all' && (item.detection_class || item.class_name) !== className) return false;
        return true;
      }),
    [items, category, severity, className]
  );

  const markerGroups = useMemo(() => groupDetectionsByCoords(filteredItems), [filteredItems]);

  const filtersActive = category !== 'all' || severity !== 'all' || className !== 'all';
  const bounds = useMemo(() => computeBounds(filteredItems), [filteredItems]);
  const visibleFocusId =
    focusDetectionId && filteredItems.some((item) => item.id === focusDetectionId)
      ? focusDetectionId
      : null;

  const clearFilters = useCallback(() => {
    setCategory('all');
    setSeverity('all');
    setClassName('all');
  }, []);

  const openDetail = useCallback(
    (id) => {
      setDetailId(id);
      setSearchParams(
        (previous) => {
          const next = new URLSearchParams(previous);
          next.set('detection', String(id));
          return next;
        },
        { replace: true }
      );
    },
    [setSearchParams]
  );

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

  const refresh = useCallback(() => setRefreshTick((tick) => tick + 1), []);

  const openGpsPicker = useCallback(() => {
    setToast('');
    setPickerOpen(true);
  }, []);

  const gpsVideos = gpsStatus?.videos || [];
  const totalDetections = stats?.total_detections ?? items.length;
  const excludedDetections = stats?.unlocated_detections ?? 0;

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
                onClick={refresh}
                disabled={loading || refreshing}
              >
                {refreshing ? (
                  <>
                    <Spinner small /> Refreshing…
                  </>
                ) : (
                  'Refresh'
                )}
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={openGpsPicker}>
                Attach GPX Track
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
            <span className="badge badge-count" title="Visible geolocated markers">
              {filteredItems.length}
            </span>
          </div>
          <div className="card-body">
            <p className="helper-text">
              {filtersActive
                ? `${filteredItems.length} of ${items.length} geolocated detection(s) match the active filters.`
                : `${items.length} detection(s) have real coordinates and are plotted below.`}
              {stats ? ` ${excludedDetections} of ${totalDetections} detection(s) stay off the map because they have no coordinates.` : ''}
            </p>
            <div className="map-bounds">
              <span className="map-bounds-label">Visible coordinate bounds</span>
              {bounds ? (
                <>
                  <span className="map-bounds-value mono">
                    SW&nbsp; {formatCoord(bounds.minLat)}, {formatCoord(bounds.minLon)}
                  </span>
                  <span className="map-bounds-value mono">
                    NE&nbsp; {formatCoord(bounds.maxLat)}, {formatCoord(bounds.maxLon)}
                  </span>
                </>
              ) : (
                <span className="map-bounds-value mono">—</span>
              )}
            </div>

            {stats && (
              <dl className="map-stats-grid">
                <div>
                  <dt>Located detections</dt>
                  <dd>{stats.located_detections}</dd>
                </div>
                <div>
                  <dt>Excluded (no GPS)</dt>
                  <dd>{stats.unlocated_detections}</dd>
                </div>
                <div>
                  <dt>GPS track points</dt>
                  <dd>{stats.total_gps_records}</dd>
                </div>
                <div>
                  <dt>Videos with GPX</dt>
                  <dd>
                    {stats.videos_with_gps}/{stats.videos_total}
                  </dd>
                </div>
              </dl>
            )}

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

        {filteredItems.length > 0 && (
          <section className="card map-list-card">
            <div className="card-header">
              <h2 className="card-title">Markers</h2>
              <span className="badge badge-count">{filteredItems.length}</span>
            </div>
            <div className="map-marker-list">
              {filteredItems.map((item) => (
                <button
                  type="button"
                  className={`map-marker-item${detailId === item.id ? ' active' : ''}`}
                  key={item.id}
                  onClick={() => openDetail(item.id)}
                >
                  <span
                    className="legend-dot"
                    style={{ background: SEVERITY_COLORS[item.severity] || '#5b6b82' }}
                  />
                  <span className="map-marker-item-main">
                    <strong>{item.display_name || titleCase(item.detection_class || item.class_name)}</strong>
                    <span className="mono">
                      {formatCoord(item.latitude)}, {formatCoord(item.longitude)}
                    </span>
                    <span className="map-marker-item-sub">
                      {item.video_name || item.video_source || `Video #${item.video_id}`} · frame{' '}
                      {item.frame_number ?? item.frame_index ?? '—'} ·{' '}
                      {Number(item.video_timestamp ?? item.frame_timestamp).toFixed(2)} s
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
        {toast && (
          <div className="alert alert-success map-toast" role="status">
            <div className="alert-content">{toast}</div>
            <div className="alert-actions">
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => setToast('')} aria-label="Dismiss">
                ✕
              </button>
            </div>
          </div>
        )}

        <div className="map-card">
          {error && (
            <div className="map-error">
              <ErrorBanner message={error} onRetry={refresh} />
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
            <MapController items={filteredItems} focusDetectionId={visibleFocusId} />
            {markerGroups.map((group) => {
              if (group.items.length === 1) {
                const item = group.items[0];
                return (
                  <Marker
                    key={item.id}
                    position={[item.latitude, item.longitude]}
                    icon={iconCache[item.severity] || iconCache.unknown}
                  >
                    <Popup minWidth={250} maxWidth={310}>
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
                          {item.display_name || titleCase(item.detection_class || item.class_name)}
                          <span className="mono">{item.detection_code}</span>
                        </div>
                        <div className="map-popup-badges">
                          <SeverityBadge severity={item.severity} />
                          <LocationBadge status={item.location_status} />
                        </div>
                        <dl className="map-popup-meta">
                          <div>
                            <dt>Category</dt>
                            <dd>{CATEGORY_LABELS[item.category] || titleCase(item.category)}</dd>
                          </div>
                          <div>
                            <dt>Confidence</dt>
                            <dd>{(Number(item.confidence) * 100).toFixed(1)}%</dd>
                          </div>
                          <div>
                            <dt>Severity</dt>
                            <dd>{titleCase(item.severity)}</dd>
                          </div>
                          <div>
                            <dt>Latitude</dt>
                            <dd className="mono">{formatCoord(item.latitude)}</dd>
                          </div>
                          <div>
                            <dt>Longitude</dt>
                            <dd className="mono">{formatCoord(item.longitude)}</dd>
                          </div>
                          <div>
                            <dt>Video timestamp</dt>
                            <dd>{Number(item.video_timestamp ?? item.frame_timestamp).toFixed(2)} s</dd>
                          </div>
                          <div>
                            <dt>Frame number</dt>
                            <dd>{item.frame_number ?? item.frame_index ?? '—'}</dd>
                          </div>
                          <div>
                            <dt>Video name</dt>
                            <dd>{item.video_name || item.video_source || `Video #${item.video_id}`}</dd>
                          </div>
                          {item.gps_timestamp && (
                            <div>
                              <dt>GPS timestamp</dt>
                              <dd>{formatDateTime(item.gps_timestamp)}</dd>
                            </div>
                          )}
                          <div>
                            <dt>Location source</dt>
                            <dd>{locationStatusLabel(item.location_status)}</dd>
                          </div>
                        </dl>
                        <button
                          type="button"
                          className="btn btn-primary btn-sm btn-block"
                          onClick={() => openDetail(item.id)}
                        >
                          View detection frame
                        </button>
                      </div>
                    </Popup>
                  </Marker>
                );
              }

              return (
                <Marker
                  key={`group:${group.key}`}
                  position={[group.latitude, group.longitude]}
                  icon={makeGroupedMarkerIcon(group.maxSeverity, group.items.length)}
                >
                  <Popup minWidth={270} maxWidth={330}>
                    <div className="map-popup map-popup-group">
                      <div className="map-popup-group-head">
                        <strong>{group.items.length} detections at this location</strong>
                        <span className="mono">
                          {formatCoord(group.latitude)}, {formatCoord(group.longitude)}
                        </span>
                      </div>
                      <div className="map-popup-group-list">
                        {group.items.map((item) => (
                          <div className="map-popup-group-item" key={item.id}>
                            <div className="map-popup-title">
                              {item.display_name || titleCase(item.detection_class || item.class_name)}
                              <span className="mono">{item.detection_code}</span>
                            </div>
                            <div className="map-popup-badges">
                              <SeverityBadge severity={item.severity} />
                              <LocationBadge status={item.location_status} />
                            </div>
                            <dl className="map-popup-meta">
                              <div>
                                <dt>Category</dt>
                                <dd>{CATEGORY_LABELS[item.category] || titleCase(item.category)}</dd>
                              </div>
                              <div>
                                <dt>Confidence</dt>
                                <dd>{(Number(item.confidence) * 100).toFixed(1)}%</dd>
                              </div>
                              <div>
                                <dt>Severity</dt>
                                <dd>{titleCase(item.severity)}</dd>
                              </div>
                              <div>
                                <dt>Latitude</dt>
                                <dd className="mono">{formatCoord(item.latitude)}</dd>
                              </div>
                              <div>
                                <dt>Longitude</dt>
                                <dd className="mono">{formatCoord(item.longitude)}</dd>
                              </div>
                              <div>
                                <dt>Video name</dt>
                                <dd>{item.video_name || item.video_source || `Video #${item.video_id}`}</dd>
                              </div>
                              <div>
                                <dt>Frame number</dt>
                                <dd>{item.frame_number ?? item.frame_index ?? '—'}</dd>
                              </div>
                              <div>
                                <dt>Detection timestamp</dt>
                                <dd>{Number(item.video_timestamp ?? item.frame_timestamp).toFixed(2)} s</dd>
                              </div>
                            </dl>
                            <button
                              type="button"
                              className="btn btn-primary btn-sm btn-block"
                              onClick={() => openDetail(item.id)}
                            >
                              View detection frame
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  </Popup>
                </Marker>
              );
            })}
          </MapContainer>

          {loading && (
            <div className="map-overlay">
              <div className="map-loading-pill">
                <span className="spinner spinner-small" /> Loading located detections…
              </div>
            </div>
          )}

          {!loading && !error && loaded && items.length === 0 && (
            <div className="map-overlay map-overlay-empty">
              <div className="map-empty-card">
                <div className="empty-icon" aria-hidden="true">
                  ◈
                </div>
                <h3>No geolocated detections yet.</h3>
                <p>
                  Only detections with real coordinates (from manual road coordinates or an aligned GPX track) are
                  plotted. Upload a video with coordinates or attach a GPX track, then run AI analysis. No coordinates
                  are ever invented.
                </p>
                <div className="map-empty-actions">
                  <button type="button" className="btn btn-primary btn-sm" onClick={openGpsPicker}>
                    Attach GPX Track
                  </button>
                  <Link to="/results" className="btn btn-secondary btn-sm">
                    View All Detections
                  </Link>
                </div>
              </div>
            </div>
          )}

          {!loading && !error && loaded && items.length > 0 && filteredItems.length === 0 && (
            <div className="map-overlay map-overlay-empty">
              <div className="map-empty-card">
                <div className="empty-icon" aria-hidden="true">
                  ◈
                </div>
                <h3>No markers match these filters</h3>
                <p>Widen or clear the filters to see the other mapped detections.</p>
                <div className="map-empty-actions">
                  <button type="button" className="btn btn-primary btn-sm" onClick={clearFilters}>
                    Clear filters
                  </button>
                  <Link to="/results" className="btn btn-secondary btn-sm">
                    View All Detections
                  </Link>
                </div>
              </div>
            </div>
          )}
        </div>
        <p className="map-attribution-note">
          Base map © OpenStreetMap contributors. Map data is rendered with Leaflet; markers come only from{' '}
          <code>/api/map/detections</code>. Filters run locally on the loaded markers; Refresh reloads{' '}
          <code>/api/map/detections</code>, <code>/api/map/statistics</code> and <code>/api/gps/status</code>.
        </p>
      </section>

      {pickerOpen && (
        <Modal
          title="Attach GPX Track"
          subtitle="Choose a video to attach or replace its timestamped GPX track"
          onClose={() => setPickerOpen(false)}
          size="lg"
        >
          <div className="gps-picker">
            <div className="alert alert-info">
              <div className="alert-content">
                GPX points are matched to detection timestamps using the video start time (UTC) plus an optional time
                offset. Detections outside the track stay off the map; no coordinates are guessed.
              </div>
            </div>
            {!gpsStatus ? (
              <LoadingBlock label="Loading videos and GPS coverage…" />
            ) : gpsVideos.length === 0 ? (
              <div className="gps-picker-empty">
                <p className="muted">No videos have been uploaded yet.</p>
                <Link to="/upload" className="btn btn-primary btn-sm" onClick={() => setPickerOpen(false)}>
                  Go to Upload
                </Link>
              </div>
            ) : (
              <div className="gps-video-list">
                {gpsVideos.map((video) => (
                  <div className="gps-video-row" key={video.video_id}>
                    <div className="gps-video-main">
                      <div className="gps-video-title">
                        <span className="mono">#{video.video_id}</span>
                        <strong>{video.original_filename}</strong>
                        <span className={`badge status-badge status-${video.processing_status}`}>
                          {titleCase(video.processing_status)}
                        </span>
                      </div>
                      <div className="gps-video-meta">
                        <span>
                          {video.record_count} GPS point(s){' '}
                          {video.has_gps
                            ? video.alignment === 'absolute'
                              ? '· absolute alignment'
                              : '· first-point alignment'
                            : '· not attached'}
                        </span>
                        <span>
                          {video.located_detections}/{video.total_detections} detection(s) located
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => {
                        setPickerOpen(false);
                        setGpsVideo({ id: video.video_id, original_filename: video.original_filename });
                      }}
                    >
                      {video.has_gps ? 'Manage GPX' : 'Attach GPX'}
                    </button>
                  </div>
                ))}
              </div>
            )}
            <div className="modal-footer-inline">
              <button type="button" className="btn btn-secondary" onClick={() => setPickerOpen(false)}>
                Close
              </button>
            </div>
          </div>
        </Modal>
      )}

      {gpsVideo && (
        <GpsUploadModal
          video={gpsVideo}
          onClose={() => setGpsVideo(null)}
          onUploaded={(result) => {
            setToast(result?.message || 'GPX track uploaded and locations synchronised.');
            setRefreshTick((tick) => tick + 1);
          }}
        />
      )}

      {detailId && <DetectionDetailModal detectionId={detailId} onClose={closeDetail} />}
    </div>
  );
}
