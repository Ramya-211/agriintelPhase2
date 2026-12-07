import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter } from 'react-router-dom';
import AppRoutes from './routes.jsx';
import { AuthProvider } from './auth.jsx';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Retry only transient failures (network / 5xx); never retry validation or auth errors.
      retry: (count, err) => count < 2 && err?.retryable === true,
      refetchOnWindowFocus: false,
    },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter><AuthProvider><AppRoutes /></AuthProvider></BrowserRouter>
    </QueryClientProvider>
  );
}
