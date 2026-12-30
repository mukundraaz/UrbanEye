-- Urban Eye — MySQL 8 reference schema (utf8mb4).
-- The FastAPI backend also creates these tables automatically on startup
-- (SQLAlchemy Base.metadata.create_all). This file documents the exact
-- structure and can be used to create the schema manually.

CREATE DATABASE IF NOT EXISTS urbaneye_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE urbaneye_db;

CREATE TABLE IF NOT EXISTS users (
  id INT NOT NULL AUTO_INCREMENT,
  full_name VARCHAR(120) NOT NULL,
  email VARCHAR(255) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  role VARCHAR(30) NOT NULL DEFAULT 'user',
  created_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS uploaded_videos (
  id INT NOT NULL AUTO_INCREMENT,
  filename VARCHAR(255) NOT NULL,
  original_filename VARCHAR(255) NOT NULL,
  file_path VARCHAR(500) NOT NULL,
  file_size_bytes INT NOT NULL DEFAULT 0,
  duration FLOAT NULL,
  fps FLOAT NULL,
  width INT NULL,
  height INT NULL,
  upload_time DATETIME NOT NULL,
  processing_status VARCHAR(20) NOT NULL DEFAULT 'uploaded',
  processing_progress INT NOT NULL DEFAULT 0,
  processed_frames INT NOT NULL DEFAULT 0,
  total_frames INT NULL,
  error_message TEXT NULL,
  owner_id INT NULL,
  latitude DOUBLE NULL,
  longitude DOUBLE NULL,
  video_start_utc DATETIME NULL,
  gps_time_offset_seconds FLOAT NOT NULL DEFAULT 0,
  gps_alignment VARCHAR(20) NULL,
  gps_source_filename VARCHAR(255) NULL,
  PRIMARY KEY (id),
  KEY ix_uploaded_videos_owner_id (owner_id),
  KEY ix_uploaded_videos_processing_status (processing_status),
  KEY ix_uploaded_videos_status_upload_time (processing_status, upload_time),
  CONSTRAINT fk_uploaded_videos_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS departments (
  id INT NOT NULL AUTO_INCREMENT,
  department_name VARCHAR(160) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_departments_department_name (department_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS detections (
  id INT NOT NULL AUTO_INCREMENT,
  video_id INT NOT NULL,
  class_name VARCHAR(64) NOT NULL,
  confidence FLOAT NOT NULL,
  bbox_x1 FLOAT NOT NULL,
  bbox_y1 FLOAT NOT NULL,
  bbox_x2 FLOAT NOT NULL,
  bbox_y2 FLOAT NOT NULL,
  frame_timestamp FLOAT NOT NULL,
  frame_index INT NULL,
  latitude DOUBLE NULL,
  longitude DOUBLE NULL,
  location_status VARCHAR(24) NOT NULL DEFAULT 'unavailable',
  severity VARCHAR(16) NOT NULL,
  annotated_frame_path VARCHAR(500) NOT NULL,
  created_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  KEY ix_detections_video_id (video_id),
  KEY ix_detections_class_name (class_name),
  KEY ix_detections_location_status (location_status),
  KEY ix_detections_severity (severity),
  KEY ix_detections_video_class (video_id, class_name),
  KEY ix_detections_coordinates (latitude, longitude),
  CONSTRAINT fk_detections_video FOREIGN KEY (video_id) REFERENCES uploaded_videos (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS issues (
  id INT NOT NULL AUTO_INCREMENT,
  detection_id INT NOT NULL,
  issue_status VARCHAR(24) NOT NULL DEFAULT 'open',
  department_id INT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_issues_detection_id (detection_id),
  KEY ix_issues_issue_status (issue_status),
  KEY ix_issues_department_id (department_id),
  KEY ix_issues_status_department (issue_status, department_id),
  CONSTRAINT fk_issues_detection FOREIGN KEY (detection_id) REFERENCES detections (id) ON DELETE CASCADE,
  CONSTRAINT fk_issues_department FOREIGN KEY (department_id) REFERENCES departments (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS gps_records (
  id INT NOT NULL AUTO_INCREMENT,
  video_id INT NOT NULL,
  timestamp DATETIME NOT NULL,
  latitude DOUBLE NOT NULL,
  longitude DOUBLE NOT NULL,
  created_at DATETIME NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_gps_records_video_timestamp (video_id, timestamp),
  KEY ix_gps_records_video_id (video_id),
  KEY ix_gps_records_video_time (video_id, timestamp),
  CONSTRAINT fk_gps_records_video FOREIGN KEY (video_id) REFERENCES uploaded_videos (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO departments (department_name) VALUES
  ('Public Works Department'),
  ('Road Maintenance Authority'),
  ('Traffic Engineering Cell'),
  ('Municipal Drainage Department');
