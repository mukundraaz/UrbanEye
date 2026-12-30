import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Spinner } from '../components/ui.jsx';
import { useAuth } from '../context/AuthContext.jsx';

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event) {
    event.preventDefault();
    setError('');
    if (fullName.trim().length < 2) {
      setError('Enter your full name (at least 2 characters).');
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError('Enter a valid email address.');
      return;
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.');
      return;
    }
    if (new TextEncoder().encode(password).length > 72) {
      setError('Password is too long (maximum 72 bytes).');
      return;
    }
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setSubmitting(true);
    try {
      await register({ fullName: fullName.trim(), email: email.trim(), password });
      navigate('/', { replace: true });
    } catch (err) {
      setError(err.message || 'Registration failed. Please try again.');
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
        <h1>Turn road footage into actionable repair work.</h1>
        <p className="auth-hero-text">
          One workspace for road condition surveys: detect defects with a trained YOLOv8 model, place
          them on a map using real GPS tracks, and manage resolution with municipal departments.
        </p>
        <div className="auth-steps">
          <div className="auth-step">
            <span className="auth-step-number">1</span>
            <div>
              <strong>Upload</strong>
              <span>MP4, AVI or MOV road footage with a matching GPX track.</span>
            </div>
          </div>
          <div className="auth-step">
            <span className="auth-step-number">2</span>
            <div>
              <strong>Analyse</strong>
              <span>Frame sampling, YOLOv8 detection, severity rules and annotated keyframes.</span>
            </div>
          </div>
          <div className="auth-step">
            <span className="auth-step-number">3</span>
            <div>
              <strong>Act</strong>
              <span>Filter the map, assign departments, track issues and export reports.</span>
            </div>
          </div>
        </div>
      </section>

      <section className="auth-panel">
        <div className="auth-card">
          <h2>Create your account</h2>
          <p className="auth-card-subtitle">Start surveying roads in under a minute.</p>

          {error && (
            <div className="alert alert-error" role="alert">
              <div className="alert-content">{error}</div>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="register-name">
                Full name
              </label>
              <input
                id="register-name"
                className="form-input"
                type="text"
                autoComplete="name"
                placeholder="e.g. Priya Sharma"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                disabled={submitting}
                required
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="register-email">
                Email address
              </label>
              <input
                id="register-email"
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
            <div className="form-row">
              <div className="form-group">
                <label className="form-label" htmlFor="register-password">
                  Password
                </label>
                <input
                  id="register-password"
                  className="form-input"
                  type="password"
                  autoComplete="new-password"
                  placeholder="At least 8 characters"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  disabled={submitting}
                  required
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="register-confirm">
                  Confirm password
                </label>
                <input
                  id="register-confirm"
                  className="form-input"
                  type="password"
                  autoComplete="new-password"
                  placeholder="Repeat password"
                  value={confirm}
                  onChange={(event) => setConfirm(event.target.value)}
                  disabled={submitting}
                  required
                />
              </div>
            </div>
            <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
              {submitting ? (
                <>
                  <Spinner light small /> Creating account…
                </>
              ) : (
                'Create account'
              )}
            </button>
          </form>

          <p className="auth-switch">
            Already have an account? <Link to="/login">Sign in</Link>
          </p>
        </div>
      </section>
    </div>
  );
}
