import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import GpsUploadModal from '../components/GpsUploadModal.jsx';
import {
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  ProgressBar,
  SuccessBanner,
} from '../components/ui.jsx';
import {
  analysisApi,
  formatBytes,
  formatDateTime,
  formatDuration,
  systemApi,
  uploadVideo,
  videosApi,
} from '../services/api.js';

const ALLOWED_EXTENSIONS = ['.mp4', '.avi', '.mov'];
const MAX_FILE_BYTES = 500 * 1024 * 1024;

function validateFile(file) {
  if (!file) return 'Choose a video file first.';
  const name = file.name || '';
  const extension = name.includes('.') ? name.slice(name.lastIndexOf('.')).toLowerCase() : '';
  if (!ALLOWED_EXTENSIONS.includes(extension)) {
    return `Unsupported format "${extension || 'unknown'}". Allowed formats: MP4, AVI, MOV.`;
  }
  if (file.size === 0) return 'The selected file is empty.';
  if (file.size > MAX_FILE_BYTES) return 'File is larger than the 500 MB upload limit.';
  return '';
}

const STATUS_LABELS = {
  uploaded: 'Uploaded',
  queued: 'Queued',
  processing: 'Processing',
  completed: 'Completed',
  failed: 'Failed',
};

export default function UploadPage() {
  const [modelInfo, setModelInfo] = useState(null);
  const [modelError, setModelError] = useState('');

  const [videos, setVideos] = useState([]);
  const [videosLoading, setVideosLoading] = useState(true);
  const [videosError, setVideosError] = useState('');

  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [fileError, setFileError] = useState('');
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadStage, setUploadStage] = useState('idle'); // idle | uploading | validating | done
  const [uploadError, setUploadError] = useState('');
  const [uploadSuccess, setUploadSuccess] = useState('');
  const fileInputRef = useRef(null);

  const [busyAction, setBusyAction] = useState('');
  const [actionError, setActionError] = useState('');
  const [gpsVideo, setGpsVideo] = useState(null);
  const [toast, setToast] = useState('');

  const refreshVideos = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setVideosLoading(true);
    try {
      const data = await videosApi.list({ limit: 100 });
      setVideos(data.items || []);
      setVideosError('');
    } catch (err) {
      if (!silent) setVideosError(err.message || 'Could not load uploaded videos.');
    } finally {
      if (!silent) setVideosLoading(false);
    }
  }, []);

  const refreshModel = useCallback(async () => {
    try {
      const info = await systemApi.modelInfo();
      setModelInfo(info);
      setModelError(info.ready ? '' : 'The trained YOLO model is not loaded, so analysis is unavailable.');
    } catch (err) {
      setModelError(err.message || 'Could not check AI model status.');
    }
  }, []);

  useEffect(() => {
    refreshVideos();
    refreshModel();
  }, [refreshVideos, refreshModel]);

  // Manage the local preview object URL.
  useEffect(() => {
    if (!selectedFile) {
      setPreviewUrl('');
      return undefined;
    }
    const url = URL.createObjectURL(selectedFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [selectedFile]);

  // Poll while any video is queued or processing.
  const hasActiveJobs = videos.some(
    (video) => video.processing_status === 'queued' || video.processing_status === 'processing'
  );
  useEffect(() => {
    if (!hasActiveJobs) return undefined;
    const timer = setInterval(() => refreshVideos({ silent: true }), 1500);
    return () => clearInterval(timer);
  }, [hasActiveJobs, refreshVideos]);

  function chooseFile(file) {
    setUploadError('');
    setUploadSuccess('');
    const problem = validateFile(file);
    if (problem) {
      setFileError(problem);
      setSelectedFile(null);
      return;
    }
    setFileError('');
    setSelectedFile(file);
    setUploadProgress(0);
    setUploadStage('idle');
  }

  function handleDrop(event) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) chooseFile(file);
  }

  async function handleUpload(event) {
    event.preventDefault();
    setUploadError('');
    setUploadSuccess('');
    const problem = validateFile(selectedFile);
    if (problem) {
      setFileError(problem);
      return;
    }
    setUploading(true);
    setUploadProgress(0);
    setUploadStage('uploading');
    try {
      const video = await uploadVideo(selectedFile, {
        onProgress: (percent) => setUploadProgress(percent),
        onUploadComplete: () => setUploadStage('validating'),
      });
      setUploadStage('done');
      setUploadSuccess(
        `"${video.original_filename}" uploaded successfully (video #${video.id}). You can now attach a GPX track and run AI analysis below.`
      );
      setSelectedFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      await refreshVideos({ silent: true });
    } catch (err) {
      setUploadError(err.message || 'Video upload failed.');
      setUploadStage('idle');
    } finally {
      setUploading(false);
    }
  }

  async function handleAnalyze(video, force = false) {
    setActionError('');
    setToast('');
    setBusyAction(`analyze:${video.id}`);
    try {
      await analysisApi.start(video.id, { force });
      setToast(
        force
          ? `Re-analysis queued for "${video.original_filename}".`
          : `Analysis queued for "${video.original_filename}".`
      );
      await refreshVideos({ silent: true });
    } catch (err) {
      setActionError(err.message || 'Could not start analysis.');
      await refreshVideos({ silent: true });
    } finally {
      setBusyAction('');
    }
  }

  function onGpsUploaded(result) {
    setToast(result.message);
    setActionError('');
    refreshVideos({ silent: true });
  }

  const modelReady = Boolean(modelInfo?.ready);

  return (
    <div className="page-stack">
      {modelError && (
        <div className="alert alert-error" role="alert">
          <div className="alert-content">
            <strong>AI model unavailable.</strong> {modelError}
          </div>
        </div>
      )}

      {modelInfo && (
        <div className="card model-card">
          <div className="card-body model-card-body">
            <div>
              <div className="model-card-title">
                <span className={`dot ${modelInfo.ready ? 'dot-ok' : 'dot-bad'}`} />
                {modelInfo.ready ? 'Trained YOLOv8 model ready' : 'Trained YOLOv8 model not loaded'}
              </div>
              <div className="model-card-path mono">{modelInfo.path}</div>
            </div>
            <div className="model-classes">
              {(modelInfo.supported_classes.length ? modelInfo.supported_classes : modelInfo.configured_classes).map(
                (item) => (
                  <span className="class-chip" key={item.name}>
                    <span className="class-dot" style={{ background: item.color }} />
                    {item.display_name}
                    <em>{item.base_severity} base</em>
                  </span>
                )
              )}
              {modelInfo.unsupported_categories?.map((item) => (
                <span className="class-chip class-chip-off" key={item.key} title="Not present in the trained weights">
                  {item.label}
                  <em>unsupported</em>
                </span>
              ))}
            </div>
            <div className="model-meta">
              <span>Frame interval: every {modelInfo.pipeline?.frame_interval} frames</span>
              <span>Confidence ≥ {modelInfo.pipeline?.confidence_threshold}</span>
              <span>Max frames: {modelInfo.pipeline?.max_frames}</span>
              <span>Device: {modelInfo.pipeline?.device}</span>
            </div>
          </div>
        </div>
      )}

      <div className="upload-layout">
        <section className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">1 · Upload road footage</h2>
              <p className="card-note">MP4, AVI or MOV · up to 500 MB · validated with OpenCV on the server</p>
            </div>
          </div>
          <div className="card-body">
            <form onSubmit={handleUpload} noValidate>
              <div
                className={`dropzone${dragging ? ' dropzone-active' : ''}${selectedFile ? ' dropzone-has-file' : ''}`}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
                onClick={() => !uploading && fileInputRef.current?.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(event) => {
                  if ((event.key === 'Enter' || event.key === ' ') && !uploading) {
                    event.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
              >
                <input
                  ref={fileInputRef}
                  id="video-file"
                  className="visually-hidden"
                  type="file"
                  accept=".mp4,.avi,.mov,video/mp4,video/x-msvideo,video/quicktime"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    if (file) chooseFile(file);
                    event.target.value = '';
                  }}
                  disabled={uploading}
                />
                <div className="dropzone-icon" aria-hidden="true">
                  ⇧
                </div>
                <div className="dropzone-title">
                  {selectedFile ? selectedFile.name : 'Drag & drop a road video here, or click to browse'}
                </div>
                <div className="dropzone-hint">
                  {selectedFile
                    ? `${formatBytes(selectedFile.size)} · ready to upload`
                    : 'Accepted: .mp4, .avi, .mov — recordings of roads, ideally with a matching GPX track'}
                </div>
              </div>

              {fileError && (
                <div className="field-error" role="alert">
                  {fileError}
                </div>
              )}

              {previewUrl && (
                <div className="preview-panel">
                  <div className="preview-video-wrap">
                    <video className="preview-video" src={previewUrl} controls preload="metadata" playsInline />
                  </div>
                  <div className="preview-info">
                    <div className="preview-info-title">Local preview</div>
                    <p>This preview plays the file directly from your computer. It has not been uploaded yet.</p>
                    <dl className="preview-meta">
                      <div>
                        <dt>File</dt>
                        <dd>{selectedFile?.name}</dd>
                      </div>
                      <div>
                        <dt>Size</dt>
                        <dd>{formatBytes(selectedFile?.size)}</dd>
                      </div>
                      <div>
                        <dt>Type</dt>
                        <dd>{selectedFile?.type || 'unknown'}</dd>
                      </div>
                    </dl>
                    {!uploading && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => {
                          setSelectedFile(null);
                          setUploadProgress(0);
                          setUploadStage('idle');
                        }}
                      >
                        Remove file
                      </button>
                    )}
                  </div>
                </div>
              )}

              {(uploading || uploadStage === 'done') && (
                <div className="upload-progress">
                  <ProgressBar
                    value={uploadStage === 'done' ? 100 : uploadProgress}
                    label={
                      uploadStage === 'uploading'
                        ? `Uploading… ${uploadProgress}%`
                        : uploadStage === 'validating'
                          ? 'Validating video with OpenCV…'
                          : 'Upload complete'
                    }
                  />
                </div>
              )}

              {uploadError && <ErrorBanner message={uploadError} />}
              {uploadSuccess && <SuccessBanner onDismiss={() => setUploadSuccess('')}>{uploadSuccess}</SuccessBanner>}

              <div className="form-actions">
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={!selectedFile || uploading}
                >
                  {uploading ? 'Uploading…' : 'Upload video'}
                </button>
                <span className="helper-text inline">
                  The server checks the container and decodes a frame before accepting the upload.
                </span>
              </div>
            </form>
          </div>
        </section>

        <section className="card guide-card">
          <div className="card-header">
            <h2 className="card-title">How analysis works</h2>
          </div>
          <div className="card-body">
            <ol className="process-list">
              <li>
                <span className="process-step">1</span>
                <div>
                  <strong>Upload the video</strong>
                  <p>Stored on disk; duration, FPS and resolution are probed with OpenCV.</p>
                </div>
              </li>
              <li>
                <span className="process-step">2</span>
                <div>
                  <strong>Attach a GPX track (optional but needed for the map)</strong>
                  <p>Supply the video start time in UTC so GPS points align to frame timestamps.</p>
                </div>
              </li>
              <li>
                <span className="process-step">3</span>
                <div>
                  <strong>Run AI analysis</strong>
                  <p>
                    Every {modelInfo?.pipeline?.frame_interval ?? 15}th frame is sampled, run through the trained
                    YOLOv8 model, deduplicated and scored by the rule-based severity module.
                  </p>
                </div>
              </li>
              <li>
                <span className="process-step">4</span>
                <div>
                  <strong>Review results</strong>
                  <p>Inspect annotated frames, manage issues and view GPX-located detections on the map.</p>
                </div>
              </li>
            </ol>
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Video library</h2>
            <p className="card-note">Uploaded videos, processing status and actions</p>
          </div>
          <button
            type="button"
            className="btn btn-sm btn-secondary"
            onClick={() => refreshVideos()}
            disabled={videosLoading}
          >
            Refresh
          </button>
        </div>
        <div className="card-body">
          {toast && <SuccessBanner onDismiss={() => setToast('')}>{toast}</SuccessBanner>}
          {actionError && <ErrorBanner message={actionError} onDismiss={() => setActionError('')} />}
          {videosError && <ErrorBanner message={videosError} onRetry={() => refreshVideos()} />}

          {videosLoading && videos.length === 0 ? (
            <LoadingBlock label="Loading your uploaded videos…" />
          ) : videos.length === 0 ? (
            <EmptyState icon="↑" title="No videos uploaded yet">
              Upload an MP4, AVI or MOV road recording above to begin. Nothing is analysed until you start it.
            </EmptyState>
          ) : (
            <div className="video-list">
              {videos.map((video) => {
                const status = video.processing_status;
                const active = status === 'queued' || status === 'processing';
                const analyzing = busyAction === `analyze:${video.id}`;
                return (
                  <article className="video-item" key={video.id}>
                    <div className="video-item-main">
                      <div className="video-item-head">
                        <div className="video-item-title">
                          <span className="video-id mono">#{video.id}</span>
                          <span className="video-name">{video.original_filename}</span>
                        </div>
                        <span className={`badge status-badge status-${status}`}>
                          {status === 'processing' && <span className="pulse-dot" />}
                          {STATUS_LABELS[status] || status}
                        </span>
                      </div>
                      <div className="video-meta">
                        <span>{formatDateTime(video.upload_time)}</span>
                        <span>{formatDuration(video.duration)}</span>
                        <span>{video.fps !== null ? `${Number(video.fps).toFixed(2)} fps` : 'FPS unknown'}</span>
                        <span>
                          {video.width && video.height ? `${video.width} × ${video.height}` : 'Resolution unknown'}
                        </span>
                        <span>{formatBytes(video.file_size_bytes)}</span>
                      </div>
                      <div className="video-stats">
                        <span>
                          <strong>{video.detection_count}</strong> detection(s)
                        </span>
                        <span>
                          <strong>{video.gps_record_count}</strong> GPS point(s)
                        </span>
                        <span>
                          GPS:{' '}
                          <strong>
                            {video.gps_record_count > 0
                              ? video.gps_alignment === 'absolute'
                                ? 'aligned to video start time'
                                : 'aligned to first GPX point'
                              : 'not attached'}
                          </strong>
                        </span>
                      </div>

                      {active && (
                        <div className="video-progress">
                          <ProgressBar
                            value={video.processing_progress}
                            label={
                              status === 'queued'
                                ? 'Queued for analysis…'
                                : `Analysing… ${video.processed_frames}${video.total_frames ? ` / ${video.total_frames}` : ''} frame(s) · ${video.processing_progress}%`
                            }
                          />
                        </div>
                      )}

                      {status === 'completed' && (
                        <div className="video-result-line">
                          <span className="badge badge-success">Analysis complete</span>
                          <span className="muted">
                            {video.detection_count > 0
                              ? `${video.detection_count} defect(s) found. Review the annotated frames and results.`
                              : 'No road defects were detected in the sampled frames.'}
                          </span>
                        </div>
                      )}

                      {status === 'failed' && video.error_message && (
                        <div className="video-error" role="alert">
                          <strong>Analysis failed:</strong> {video.error_message}
                        </div>
                      )}
                    </div>

                    <div className="video-item-actions">
                      {(status === 'uploaded' || status === 'failed') && (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => handleAnalyze(video)}
                          disabled={analyzing || !modelReady}
                          title={!modelReady ? 'Trained YOLO model is not available' : undefined}
                        >
                          {analyzing ? 'Queuing…' : 'Start AI analysis'}
                        </button>
                      )}
                      {status === 'completed' && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => handleAnalyze(video, true)}
                          disabled={analyzing || !modelReady}
                          title="Re-run the model and replace detections and issues for this video"
                        >
                          {analyzing ? 'Queuing…' : 'Re-analyse'}
                        </button>
                      )}
                      {active && (
                        <button type="button" className="btn btn-secondary btn-sm" disabled>
                          {status === 'queued' ? 'Queued…' : 'Analysing…'}
                        </button>
                      )}
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setGpsVideo(video)}>
                        {video.gps_record_count > 0 ? 'Manage GPX' : 'Attach GPX'}
                      </button>
                      {status === 'completed' && (
                        <Link to={`/results?video=${video.id}`} className="btn btn-ghost btn-sm">
                          View results →
                        </Link>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </section>

      {gpsVideo && (
        <GpsUploadModal video={gpsVideo} onClose={() => setGpsVideo(null)} onUploaded={onGpsUploaded} />
      )}
    </div>
  );
}
