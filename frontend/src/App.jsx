import { HashRouter, Navigate, Route, Routes } from 'react-router-dom'
import './App.css'
import { AppShell } from './components/AppShell'
import { ReviewProvider } from './context/ReviewContext'
import { DashboardPage } from './pages/DashboardPage'
import { HelpPage } from './pages/HelpPage'
import { HistoryPage } from './pages/HistoryPage'
import { NewReviewPage } from './pages/NewReviewPage'
import { SavedReviewPage } from './pages/SavedReviewPage'
import { SettingsPage } from './pages/SettingsPage'

function App() {
  return (
    <HashRouter>
      <ReviewProvider>
        <AppShell>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/new" element={<NewReviewPage />} />
            <Route path="/review/live" element={<Navigate to="/new" replace />} />
            <Route path="/reviews" element={<HistoryPage />} />
            <Route path="/reviews/:id" element={<SavedReviewPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/help" element={<HelpPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppShell>
      </ReviewProvider>
    </HashRouter>
  )
}

export default App
