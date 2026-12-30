import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { Spinner } from '../components/ui.jsx';
import { useAuth } from '../context/AuthContext.jsx';

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    if (!email.trim() || !password) {
      setError('Enter your email address and password.');
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      navigate(location.state?.from || '/', { replace: true });
    } catch (err) {
      setError(err.message || 'Sign in failed. Please try again.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-page">
      <section className="auth-hero">
        <div className="auth-brand">
          <div className="brand-mark brand-mark-large" aria-hidden="true">
            <img src="/urban-eye-logo.jpg" alt="" className="brand-logo-img" />
          </div>
          <span>URBAN EYE</span>
        </div>
        <h1>See every road defect before it becomes a crisis.</h1>
        <p className="auth-hero-text">
          Upload road footage, let the trained YOLOv8 model find potholes and cracks, attach real GPS
          coordinates from your GPX track, and route issues to the right department.
        </p>
        <ul className="auth-feature-list">
          <li>
            <span className="feature-dot" /> Real YOLOv8 inference with annotated evidence frames
          </li>
          <li>
            <span className="feature-dot" /> Rule-based severity scoring (Low → Critical)
          </li>
          <li>
            <span className="feature-dot" /> Truthful Leaflet map — markers only from real GPX data
          </li>
          <li>
            <span className="feature-dot" /> Issue assignment, status tracking and CSV / JSON exports
          </li>
        </ul>
        <p className="auth-hero-note">
          Detects potholes, alligator cracks, transverse cracks and longitudinal cracks. Other road
          categories are not supported by the loaded model.
        </p>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <h2>Sign in</h2>
          <p className="auth-card-subtitle">Access the Urban Eye operations console.</p>

          {error && (
            <div className="alert alert-error" role="alert">
              <div className="alert-content">{error}</div>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="login-email">
                Email address
              </label>
              <input
                id="login-email"
                className="form-input"
                type="email"
                autoComplete="email"
                placeholder="engineer@city.gov"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                disabled={submitting}
                required
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="login-password">
                Password
              </label>
              <input
                id="login-password"
                className="form-input"
                type="password"
                autoComplete="current-password"
                placeholder="Enter your password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                disabled={submitting}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
              {submitting ? (
                <>
                  <Spinner light small /> Signing in…
                </>
              ) : (
                'Sign in'
              )}
            </button>
          </form>

          <p className="auth-switch">
            New to Urban Eye? <Link to="/register">Create an account</Link>
          </p>
        </div>
      </section>
    </div>
  );
}
