import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Layout } from './components/Layout'
import { FeaturePreviewPage } from './pages/FeaturePreviewPage'
import { HomePage } from './pages/HomePage'
import { MatchCentrePage } from './pages/MatchCentrePage'
import { NotFoundPage } from './pages/NotFoundPage'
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
      <ErrorBoundary>
        <BrowserRouter>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/" element={<HomePage />} />
              <Route path="/matches" element={<Navigate to="/matches/demo" replace />} />
              <Route path="/matches/:id" element={<MatchCentrePage />} />
              <Route
                path="/predictions"
                element={<FeaturePreviewPage featureKey="predictions" />}
              />
              <Route
                path="/leaderboard"
                element={<FeaturePreviewPage featureKey="leaderboard" />}
              />
              <Route path="/chat" element={<FeaturePreviewPage featureKey="chat" />} />
              <Route path="/ask" element={<FeaturePreviewPage featureKey="ask" />} />
              <Route path="/auth" element={<FeaturePreviewPage featureKey="auth" />} />
              <Route path="/admin" element={<FeaturePreviewPage featureKey="admin" />} />
              <Route path="/system" element={<SystemStatusPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ErrorBoundary>
    </QueryClientProvider>
  )
}

export default App
