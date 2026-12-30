import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { systemApi } from '../services/api.js';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: '▦', end: true },
  { to: '/upload', label: 'Video Upload', icon: '↑' },
  { to: '/results', label: 'Detection Results', icon: '▣' },
  { to: '/map', label: 'Live Map', icon: '◈' },
  { to: '/issues', label: 'Issue Management', icon: '✎' },
  { to: '/reports', label: 'Reports', icon: '⇩' },
];

const PAGE_TITLES = {
  '/': { title: 'Dashboard', subtitle: 'Network-wide road condition overview from live database records' },
  '/upload': { title: 'Video Upload & AI Analysis', subtitle: 'Upload road footage, align a GPX track and run the trained YOLOv8 pipeline' },
  '/results': { title: 'Detection Results', subtitle: 'Review every detection, annotated frame and its synchronised location' },
  '/map': { title: 'Geospatial Map', subtitle: 'Only detections with real GPX-backed coordinates appear on the map' },
  '/issues': { title: 'Issue Management', subtitle: 'Assign detections to municipal departments and track resolution' },
  '/reports': { title: 'Reports & Exports', subtitle: 'Download detection and issue data as CSV or JSON' },
};

export default function Layout() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [modelReady, setModelReady] = useState(null);

  useEffect(() => {
    setSidebarOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    let active = true;
    systemApi
      .health()
      .then((data) => {
        if (active) setModelReady(Boolean(data?.model?.ready));
      })
      .catch(() => {
        if (active) setModelReady(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const meta = PAGE_TITLES[location.pathname] || { title: 'Urban Eye', subtitle: '' };
  const initials = (user?.full_name || 'U')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join('');

  return (
    <div className="app-shell">
      <aside className={`sidebar${sidebarOpen ? ' sidebar-open' : ''}`} aria-label="Primary navigation">
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true">
            <img src="/urban-eye-logo.jpg" alt="" className="brand-logo-img" />
          </div>
          <div>
            <div className="brand-name">URBAN EYE</div>
            <div className="brand-tag">Road &amp; Traffic Intelligence</div>
          </div>
          <button
            type="button"
            className="sidebar-close"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
          >
            ✕
          </button>
        </div>

        <nav className="nav-links">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              <span className="nav-icon" aria-hidden="true">
                {item.icon}
              </span>
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="model-indicator" title="Trained YOLOv8 detection model status">
            <span className={`dot ${modelReady === null ? 'dot-wait' : modelReady ? 'dot-ok' : 'dot-bad'}`} />
            <span>{modelReady === null ? 'Checking model…' : modelReady ? 'Trained YOLO model ready' : 'Model unavailable'}</span>
          </div>
          <div className="sidebar-user">
            <div className="avatar" aria-hidden="true">
              {initials}
            </div>
            <div className="sidebar-user-info">
              <div className="sidebar-user-name">{user?.full_name}</div>
              <div className="sidebar-user-email">{user?.email}</div>
            </div>
          </div>
          <button type="button" className="btn btn-sidebar-logout" onClick={logout}>
            Sign out
          </button>
        </div>
      </aside>

      {sidebarOpen && <div className="sidebar-scrim" onClick={() => setSidebarOpen(false)} aria-hidden="true" />}

      <div className="main-area">
        <header className="topbar">
          <button
            type="button"
            className="hamburger"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open navigation"
          >
            ☰
          </button>
          <div className="topbar-titles">
            <h1 className="topbar-title">{meta.title}</h1>
            {meta.subtitle && <p className="topbar-subtitle">{meta.subtitle}</p>}
          </div>
          <div className="topbar-role">
            <span className="badge badge-role">{user?.role === 'admin' ? 'Administrator' : 'Field Engineer'}</span>
          </div>
        </header>
        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
