import { Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { LoginScreen } from './components/LoginScreen';
import { GarimpoProvider, useGarimpo } from './context/GarimpoContext';
import { BrainPage } from './pages/BrainPage';
import { ChatPage } from './pages/ChatPage';
import { ConnectionsPage } from './pages/ConnectionsPage';
import { DashboardPage } from './pages/DashboardPage';
import { FollowupPage } from './pages/FollowupPage';
import { KanbanPage } from './pages/KanbanPage';
import { ProspectingPage } from './pages/ProspectingPage';

function AppShell() {
  const { authState, login } = useGarimpo();

  if (authState.authRequired && !authState.authenticated) {
    return <LoginScreen onLogin={login} />;
  }

  return (
    <Layout>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/prospeccao" element={<ProspectingPage />} />
        <Route path="/kanban" element={<KanbanPage />} />
        <Route path="/followup" element={<FollowupPage />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/chat/:leadId" element={<ChatPage />} />
        <Route path="/cerebro" element={<BrainPage />} />
        <Route path="/conexoes" element={<ConnectionsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <GarimpoProvider>
      <AppShell />
    </GarimpoProvider>
  );
}
