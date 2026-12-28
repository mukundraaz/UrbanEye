import { useCallback, useEffect, useRef, useState } from 'react';
import { ErrorBanner, LoadingBlock, Modal, Spinner } from './ui.jsx';
import { formatDateTime, gpsApi, locationStatusLabel } from '../services/api.js';

export default function GpsUploadModal({ video, onClose, onUploaded }) {
  const [summary, setSummary] = useState(null);
  const [loadingSummary, setLoadingSummary] = useState(true);
  const [summaryError, setSummaryError] = useState('');
  const [file, setFile] = useState(null);
  const [startTime, setStartTime] = useState('');
  const [offset, setOffset] = useState('0');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState('');
  const [result, setResult] = useState(null);
  const fileInputRef = useRef(null);

  const loadSummary = useCallback(
    async (signal) => {
      setLoadingSummary(true);
      setSummaryError('');
      try {
        const data = await gpsApi.summary(video.id, signal);
        if (!signal?.aborted) setSummary(data);
      } catch (err) {
        if (err.name === 'AbortError') return;
        setSummaryError(err.message || 'Could not load GPS information.');
      } finally {
        if (!signal?.aborted) setLoadingSummary(false);
      }
    },
    [video.id]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadSummary(controller.signal);
    return () => controller.abort();
  }, [loadSummary]);

  async function handleSubmit(event) {
    event.preventDefault();
    setFormError('');
    setResult(null);
    if (!file) {
      setFormError('Choose a .gpx track file to upload.');
      return;
    }
    if (!file.name.toLowerCase().endsWith('.gpx')) {
      setFormError('Only .gpx files are supported.');
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setFormError('GPX file is larger than the 5 MB upload limit.');
      return;
    }
    const offsetNumber = Number(offset === '' ? 0 : offset);
    if (!Number.isFinite(offsetNumber)) {
      setFormError('Time offset must be a number of seconds.');
      return;
    }
    setSubmitting(true);
    try {
      const response = await gpsApi.upload({
        videoId: video.id,
        file,
        videoStartUtc: startTime.trim() || null,
        timeOffsetSeconds: offsetNumber,
      });
      setResult(response);
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      if (onUploaded) onUploaded(response);
      await loadSummary();
    } catch (err) {
      setFormError(err.message || 'GPX upload failed.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      title="Attach GPX track"
      subtitle={`${video.original_filename} · video #${video.id}`}
      onClose={onClose}
      size="lg"
    >
      <div className="gps-modal">
        <div className="alert alert-info">
          <div className="alert-content">
            Video frame timestamps are relative. Enter the absolute UTC time of the video’s first frame so GPX points
            can be matched by time, or leave it blank to align video t=0 with the first GPX point. Detections outside
            the track, or inside GPS gaps, stay <strong>location unavailable</strong> — coordinates are never guessed.
          </div>
        </div>

        <section className="gps-current">
          <h3 className="subheading">Current GPS data for this video</h3>
          {loadingSummary ? (
            <LoadingBlock label="Loading GPS summary…" />
          ) : summaryError ? (
            <ErrorBanner message={summaryError} onRetry={() => loadSummary()} />
          ) : summary && summary.record_count > 0 ? (
            <>
              <div className="gps-summary-grid">
                <div>
                  <span className="gps-stat-label">Track points</span>
                  <span className="gps-stat-value">{summary.record_count}</span>
                </div>
                <div>
                  <span className="gps-stat-label">GPS start (UTC)</span>
                  <span className="gps-stat-value small">{formatDateTime(summary.start_timestamp)}</span>
                </div>
                <div>
                  <span className="gps-stat-label">GPS end (UTC)</span>
                  <span className="gps-stat-value small">{formatDateTime(summary.end_timestamp)}</span>
                </div>
                <div>
                  <span className="gps-stat-label">Alignment</span>
                  <span className="gps-stat-value small">
                    {summary.alignment === 'absolute'
                      ? `Video t=0 → ${formatDateTime(summary.video_start_utc)}`
                      : 'Video t=0 → first GPX point'}
                  </span>
                </div>
                <div>
                  <span className="gps-stat-label">Located detections</span>
                  <span className="gps-stat-value">{summary.located_detections}</span>
                </div>
                <div>
                  <span className="gps-stat-label">Unlocated detections</span>
                  <span className="gps-stat-value">{summary.unlocated_detections}</span>
                </div>
              </div>
              <p className="helper-text">
                Source: {summary.source_filename || 'uploaded GPX'} · time offset {summary.time_offset_seconds}s ·{' '}
                {summary.located_detections + summary.unlocated_detections === 0
                  ? 'detections will be located after analysis, or re-synced now if results already exist'
                  : 'detections re-synchronised from timestamps'}
              </p>
            </>
          ) : (
            <p className="muted">
              No GPS track is attached to this video yet. Detections from this video will remain off the map until a
              real GPX track is uploaded and matched.
            </p>
          )}
        </section>

        <form onSubmit={handleSubmit} className="gps-form" noValidate>
          <h3 className="subheading">Upload or replace GPX track</h3>
          <div className="form-group">
            <label className="form-label" htmlFor="gps-file">
              GPX file <span className="required">*</span>
            </label>
            <input
              id="gps-file"
              ref={fileInputRef}
              className="form-input"
              type="file"
              accept=".gpx,application/gpx+xml,application/xml,text/xml"
              onChange={(event) => setFile(event.target.files?.[0] || null)}
              disabled={submitting}
            />
            <p className="form-hint">
              Timestamped GPX track, route or waypoints (UTC times in the file). Duplicate timestamps are collapsed.
              {file ? ` Selected: ${file.name}` : ''}
            </p>
          </div>

          <div className="form-row">
            <div className="form-group">
              <label className="form-label" htmlFor="gps-start">
                Video start time (UTC)
              </label>
              <input
                id="gps-start"
                className="form-input"
                type="text"
                placeholder="2026-12-26T09:30:00Z"
                value={startTime}
                onChange={(event) => setStartTime(event.target.value)}
                disabled={submitting}
              />
              <p className="form-hint">
                ISO-8601 time of the first video frame. Leave blank to align video t=0 with the first GPX point.
              </p>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="gps-offset">
                Time offset (seconds)
              </label>
              <input
                id="gps-offset"
                className="form-input"
                type="number"
                step="0.1"
                value={offset}
                onChange={(event) => setOffset(event.target.value)}
                disabled={submitting}
              />
              <p className="form-hint">Added to video timestamps before matching GPS time.</p>
            </div>
          </div>

          {formError && <ErrorBanner message={formError} />}

          {result && (
            <div className="alert alert-success" role="status">
              <div className="alert-content">
                <strong>GPX processed.</strong> {result.message} Alignment:{' '}
                {result.alignment === 'absolute'
                  ? `video t=0 → ${result.video_start_utc}`
                  : 'video t=0 → first GPX point'}
                . Located {result.located_detections} of {result.synced_detections} detection(s).
              </div>
            </div>
          )}

          <div className="modal-footer-inline">
            <button type="button" className="btn btn-secondary" onClick={onClose} disabled={submitting}>
              Close
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? (
                <>
                  <Spinner light small /> Uploading…
                </>
              ) : (
                'Upload GPX & sync locations'
              )}
            </button>
          </div>
        </form>

        {summary && summary.record_count > 0 && summary.records?.length > 0 && (
          <details className="gps-details">
            <summary>
              Preview GPS points ({summary.records.length}
              {summary.records_truncated ? ` of ${summary.record_count}` : ''})
            </summary>
            <div className="table-wrap gps-preview-table">
              <table className="data-table data-table-compact">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Timestamp (UTC)</th>
                    <th>Latitude</th>
                    <th>Longitude</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.records.slice(0, 12).map((record, index) => (
                    <tr key={record.id}>
                      <td>{index + 1}</td>
                      <td>{record.timestamp}</td>
                      <td className="mono">{Number(record.latitude).toFixed(6)}</td>
                      <td className="mono">{Number(record.longitude).toFixed(6)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="helper-text">
              Status labels used on detections: {locationStatusLabel('gps_exact')}, {locationStatusLabel('gps_interpolated')},{' '}
              {locationStatusLabel('unavailable')}.
            </p>
          </details>
        )}
      </div>
    </Modal>
  );
}
