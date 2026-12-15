import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { SessionProvider } from './session/SessionProvider';
import { ToastProvider } from './components/ui/Toast';
import { AuthLayout } from './components/login/AuthLayout';
import { AppLayout } from './components/layout/AppLayout';
import { LoginPage } from './pages/LoginPage';
import { BoardsPage } from './pages/BoardsPage';
import { StandPage } from './pages/StandPage';
import { JournalPage } from './pages/JournalPage';

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <SessionProvider>
          <Routes>
            <Route element={<AuthLayout />}>
              <Route path="/login" element={<LoginPage />} />
            </Route>

            <Route element={<AppLayout />}>
              <Route path="/boards" element={<BoardsPage />} />
              <Route path="/boards/:id" element={<StandPage />} />
              <Route path="/journal" element={<JournalPage />} />
              {/* старый адрес панели администратора: её разделы теперь в «Стендах» и «Журнале» */}
              <Route path="/admin" element={<Navigate to="/boards" replace />} />
            </Route>

            <Route path="*" element={<Navigate to="/boards" replace />} />
          </Routes>
        </SessionProvider>
      </ToastProvider>
    </BrowserRouter>
  );
}
