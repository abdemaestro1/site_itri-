import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { useApp } from './store/AppContext';
import { Sidebar } from './components/layout/Sidebar';
import { Topbar } from './components/layout/Topbar';
import { ToastStack } from './components/shared/ToastStack';
import { ErrorBoundary } from './components/shared/ErrorBoundary';
import { LoadingState } from './components/ui/Spinner';
import { ImportPage } from './pages/ImportPage';
import { EdaPage } from './pages/EdaPage';
import { PreprocessingPage } from './pages/PreprocessingPage';
import { FeatureSelectionPage } from './pages/FeatureSelectionPage';
import { ExportPage } from './pages/ExportPage';
import { NotFoundPage } from './pages/NotFoundPage';

/**
 * Every route after the import step requires a loaded, configured dataset.
 * Deep links are safe: the session is restored from localStorage first, and
 * unconfigured sessions are bounced back to the import step.
 */
function Guard({ children }) {
  const { dataset, config, restoring } = useApp();

  if (restoring) {
    return (
      <div className="mx-auto max-w-3xl pt-10">
        <LoadingState label="Restoring your session…" />
      </div>
    );
  }
  if (!dataset) return <Navigate to="/" replace />;
  if (!config) return <Navigate to="/" replace />;
  return children;
}

function HomeRoute() {
  const { dataset, config, restoring } = useApp();
  if (restoring) {
    return (
      <div className="mx-auto max-w-3xl pt-10">
        <LoadingState label="Restoring your session…" />
      </div>
    );
  }
  // Already imported + configured → jump straight to the analysis.
  if (dataset && config) return <Navigate to="/eda" replace />;
  return <ImportPage />;
}

export default function App() {
  const location = useLocation();

  return (
    <ErrorBoundary>
      <div className="flex min-h-screen bg-bg">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar />
          <main key={location.pathname} className="flex-1 px-4 py-6 md:px-6 animate-fade-in">
            <Routes>
              <Route path="/" element={<HomeRoute />} />
              <Route
                path="/eda"
                element={
                  <Guard>
                    <EdaPage />
                  </Guard>
                }
              />
              <Route
                path="/preprocessing"
                element={
                  <Guard>
                    <PreprocessingPage />
                  </Guard>
                }
              />
              <Route
                path="/feature-selection"
                element={
                  <Guard>
                    <FeatureSelectionPage />
                  </Guard>
                }
              />
              <Route
                path="/export"
                element={
                  <Guard>
                    <ExportPage />
                  </Guard>
                }
              />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </main>
        </div>
        <ToastStack />
      </div>
    </ErrorBoundary>
  );
}
