import { NavLink, Outlet } from 'react-router-dom';
import { useAuth } from '../auth.jsx';

export function Logo() {
  return (
    <span className="logo" aria-hidden="true">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
        <path d="M13 2L4 14h6l-1 8 9-12h-6l1-8z" />
      </svg>
    </span>
  );
}

function initials(text) {
  const parts = String(text).split(/[\s@.]+/).filter(Boolean);
  return ((parts[0]?.[0] || '') + (parts[1]?.[0] || '')).toUpperCase() || '?';
}

export default function Layout() {
  const { user, logout } = useAuth();
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <NavLink to="/" className="brand">
            <Logo />
            karmaAutoDesk
          </NavLink>
          <nav className="nav" aria-label="Main">
            <NavLink to="/" end>
              Automations
            </NavLink>
            <NavLink to="/new">New task</NavLink>
            <NavLink to="/skills">Skills</NavLink>
            <NavLink to="/connectors">Connectors</NavLink>
            <NavLink to="/portals">Portals</NavLink>
            <NavLink to="/history">Run history</NavLink>
            {user.role === 'admin' && <NavLink to="/users">Users</NavLink>}
          </nav>
          <span className="spacer" />
          <span className="who">
            <span className="avatar" aria-hidden="true">
              {initials(user.name || user.email)}
            </span>
            {user.name || user.email}
          </span>
          <button className="btn-quiet" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </>
  );
}
