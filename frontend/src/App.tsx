import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Layout } from './components/Layout'
import { ProtectedRoute } from './components/ProtectedRoute'
import { AuthProvider } from './context/AuthContext'
import { AdminPage } from './pages/AdminPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { MatchCentrePage } from './pages/MatchCentrePage'
import { NotFoundPage } from './pages/NotFoundPage'
import { ProfilePage } from './pages/ProfilePage'
import { SignupPage } from './pages/SignupPage'
import { SystemStatusPage } from './pages/SystemStatusPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: true,
    },
  },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ErrorBoundary>
          <BrowserRouter>
            <Routes>
              <Route element={<Layout />}>
                <Route path="/" element={<HomePage />} />
                <Route path="/matches" element={<Navigate to="/matches/demo" replace />} />
                <Route path="/matches/:id" element={<MatchCentrePage />} />
                <Route path="/login" element={<LoginPage />} />
                <Route path="/signup" element={<SignupPage />} />
                <Route path="/auth" element={<Navigate to="/login" replace />} />
                <Route
                  path="/profile"
                  element={
                    <ProtectedRoute>
                      <ProfilePage />
                    </ProtectedRoute>
                  }
                />
                <Route path="/admin" element={<AdminPage />} />
                <Route
                  path="/predictions"
                  element={<Navigate to="/matches/demo?tab=predict" replace />}
                />
                <Route
                  path="/leaderboard"
                  element={<Navigate to="/matches/demo?tab=leaderboard" replace />}
                />
                <Route path="/chat" element={<Navigate to="/matches/demo?tab=chat" replace />} />
                <Route path="/ask" element={<Navigate to="/matches/demo?tab=ask" replace />} />
                <Route path="/system" element={<SystemStatusPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Routes>
          </BrowserRouter>
        </ErrorBoundary>
      </AuthProvider>
    </QueryClientProvider>
  )
}

export default App
