import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppShell } from './components/layout/AppShell';
import { AppProvider } from './store/useAppStore';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
      refetchOnWindowFocus: false,
    },
  },
});

class AppErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          className="h-screen w-screen flex flex-col items-center justify-center gap-3 p-6 text-center"
          style={{ background: 'var(--surface-solid)', color: 'var(--ink)' }}
        >
          <h1 className="text-[16px] font-bold">AlwaysOnTime hit an unexpected UI error</h1>
          <p className="text-[13px] max-w-sm" style={{ color: 'var(--ink-secondary)' }}>
            Reload the page to reconnect to live NYC Subway feeds.
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="px-4 py-2 rounded-lg text-[13px] font-semibold cursor-pointer"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            Reload
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function App() {
  return (
    <AppErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <AppProvider>
          <AppShell />
        </AppProvider>
      </QueryClientProvider>
    </AppErrorBoundary>
  );
}

export default App;
