import { MutationCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'motion/react'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import './index.css'
import { ApiError } from './lib/api'
import { SessionProvider } from './lib/session'
import { ToastProvider } from './ui/kit'

const client = new QueryClient({
  defaultOptions: { mutations: { networkMode: 'always' }, queries: { networkMode: 'always', staleTime: 15_000, refetchOnWindowFocus: true, retry: (n, e) => n < 2 && navigator.onLine && !(e instanceof ApiError && e.status >= 400 && e.status < 500) } },
  mutationCache: new MutationCache(),
})
createRoot(document.getElementById('root')!).render(
  <StrictMode><QueryClientProvider client={client}><MotionConfig reducedMotion="user"><ToastProvider><BrowserRouter><SessionProvider><App /></SessionProvider></BrowserRouter></ToastProvider></MotionConfig></QueryClientProvider></StrictMode>,
)
