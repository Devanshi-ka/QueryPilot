import {
  Database, FileUp, LayoutDashboard, Package, ShoppingCart, Terminal, UsersRound,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { LoadingMessage } from './components/Feedback.jsx'
import Overview from './components/Overview.jsx'
import QueryWorkspace from './components/QueryWorkspace.jsx'
import RecordsPage from './components/RecordsPage.jsx'
import Sidebar from './components/Sidebar.jsx'
import UploadDataset from './components/UploadDataset.jsx'

const Analytics = lazy(() => import('./components/Analytics.jsx'))

const pages = [
  {
    id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard,
    description: 'Explore your sales data and ask questions in plain English.',
  },
  {
    id: 'query', label: 'Query workspace', icon: Terminal,
    description: 'Write a question, inspect the generated SQL, and review the results.',
  },
  {
    id: 'customers', label: 'Customers', icon: UsersRound,
    description: 'Browse customer profiles, cities, and registration dates.',
  },
  {
    id: 'products', label: 'Products', icon: Package,
    description: 'Browse the product catalog, unit prices, and current stock.',
  },
  {
    id: 'orders', label: 'Orders', icon: ShoppingCart,
    description: 'Browse order dates, quantities, and sales totals.',
  },
  {
    id: 'upload', label: 'Upload Dataset', icon: FileUp,
    description: 'Check a CSV file and preview its first 10 data rows.',
  },
]

function currentPage() {
  return pages.find((page) => `#${page.id}` === window.location.hash) ?? pages[0]
}

export default function App() {
  const [page, setPage] = useState(currentPage)
  const showWorkspace = page.id === 'dashboard' || page.id === 'query'

  useEffect(() => {
    function updatePage() {
      setPage(currentPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', updatePage)
    return () => window.removeEventListener('hashchange', updatePage)
  }, [])

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[220px_minmax(0,1fr)] xl:grid-cols-[234px_minmax(0,1fr)]">
      <Sidebar pages={pages} currentId={page.id} />
      <div className="min-w-0">
        <header className="border-b border-edge bg-white">
          <div className="mx-auto flex min-h-[62px] max-w-[1480px] items-center justify-between gap-3 px-4 sm:px-7 lg:px-9">
            <span className="text-sm font-semibold text-ink">Sales workspace</span>
            <span className="inline-flex items-center gap-2 rounded-full border border-edge bg-canvas px-3 py-1.5 text-xs font-medium text-muted">
              <Database size={14} aria-hidden="true" /> Sample data
            </span>
          </div>
        </header>

        <main id="main-content" className="mx-auto max-w-[1480px] px-4 pt-6 pb-12 sm:px-7 sm:pt-8 lg:px-9">
          <div className="mb-6">
            <h1 className="text-[1.85rem] leading-tight font-bold tracking-[-0.045em] text-ink sm:text-[2.15rem]">
              {page.label}
            </h1>
            <p className="mt-2 text-sm leading-6 text-muted">{page.description}</p>
          </div>

          {page.id === 'dashboard' && (
            <>
              <Overview />
              <Suspense fallback={<div className="mb-6"><LoadingMessage>Loading sales analytics…</LoadingMessage></div>}>
                <Analytics />
              </Suspense>
            </>
          )}
          <div hidden={!showWorkspace}>
            <QueryWorkspace />
          </div>
          {page.id === 'upload' && <UploadDataset />}
          {!showWorkspace && page.id !== 'upload' && <RecordsPage key={page.id} collection={page.id} title={page.label} />}
        </main>
      </div>
    </div>
  )
}
