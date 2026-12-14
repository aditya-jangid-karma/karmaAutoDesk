import { Navigate, Route, Routes } from 'react-router-dom';
import { useAuth } from './auth.jsx';
import Layout from './components/Layout.jsx';
import Automations from './pages/Automations.jsx';
import Connectors from './pages/Connectors.jsx';
import Dashboard from './pages/Dashboard.jsx';
import Login from './pages/Login.jsx';
import NewTask from './pages/NewTask.jsx';
import Portals from './pages/Portals.jsx';
import Skills from './pages/Skills.jsx';
import TaskDetail from './pages/TaskDetail.jsx';
import Users from './pages/Users.jsx';

function RequireAuth({ admin, children }) {
  const { user, loading } = useAuth();
  if (loading) return <p className="page muted">Loading…</p>;
  if (!user) return <Navigate to="/login" replace />;
  if (admin && user.role !== 'admin') return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  const { user } = useAuth();
  return (
    <Routes>
      <Route path="/login" element={user ? <Navigate to="/" replace /> : <Login />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<Automations />} />
        <Route path="history" element={<Dashboard />} />
        <Route path="skills" element={<Skills />} />
        <Route path="connectors" element={<Connectors />} />
        <Route path="portals" element={<Portals />} />
        <Route path="new" element={<NewTask />} />
        <Route path="tasks/:id" element={<TaskDetail />} />
        <Route
          path="users"
          element={
            <RequireAuth admin>
              <Users />
            </RequireAuth>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
