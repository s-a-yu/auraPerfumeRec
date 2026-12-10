import { Link } from 'react-router-dom';
import GoogleButton from './GoogleButton';

// Shown at /register while email sign-up is disabled.
const GoogleSignup = () => (
  <section style={{ minHeight: '100vh', background: 'linear-gradient(135deg, #f5f7fa 0%, #e8ecf1 100%)', padding: '100px 16px 60px', display: 'flex', alignItems: 'center' }}>
    <div style={{ maxWidth: 420, width: '100%', margin: '0 auto', textAlign: 'center' }}>
      <h1 style={{ fontSize: 34, fontWeight: 700, color: '#2c3e50', marginBottom: 12 }}>Create your account</h1>
      <p style={{ fontSize: 16, color: '#7f8c8d', marginBottom: 32 }}>
        Save perfumes you like and chat with Aura for personalized picks.
      </p>
      <div style={{ background: '#fff', borderRadius: 20, padding: 28, boxShadow: '0 4px 16px rgba(0,0,0,0.06)' }}>
        <GoogleButton label="Sign up with Google" />
        <p style={{ fontSize: 14, color: '#7f8c8d', margin: '20px 0 0' }}>
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </div>
    </div>
  </section>
);

export default GoogleSignup;
