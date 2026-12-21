import {
  Database, FileUp, LayoutDashboard, Package, ShoppingCart, Terminal, UsersRound,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { deleteDataset, getDatasetError, getDatasets, isUnavailableDataset } from './api.js'
import CsvDatasetDashboard from './components/CsvDatasetDashboard.jsx'
import DatasetManagement from './components/DatasetManagement.jsx'
import DatasetSelector from './components/DatasetSelector.jsx'
import { LoadingMessage } from './components/Feedback.jsx'
import Overview from './components/Overview.jsx'
import QueryWorkspace from './components/QueryWorkspace.jsx'
import RecordsPage from './components/RecordsPage.jsx'
import Sidebar from './components/Sidebar.jsx'
import UploadDataset from './components/UploadDataset.jsx'
import { useApiData } from './useApiData.js'

const Analytics = lazy(() => import('./components/Analytics.jsx'))

const pages = [
  {
    id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard,
    description: 'Explore your sales data and ask questions in plain English.',
  },
  {
    id: 'query', label: 'Query workspace', icon: Terminal,
    description: 'Ask in your own words and see the answer from your data.',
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
  {
    id: 'datasets', label: 'Dataset Management', icon: Database,
    description: 'Review and delete the CSV datasets imported in this session.',
  },
]

function currentPage() {
  return pages.find((page) => `#${page.id}` === window.location.hash) ?? pages[0]
}

export default function App() {
  const [page, setPage] = useState(currentPage)
  const [selectedDataset, setSelectedDataset] = useState(null)
  const [deletingDataset, setDeletingDataset] = useState(false)
  const deletionPending = useRef(false)
  const available = useApiData(getDatasets, getDatasetError)
  const showWorkspace = page.id === 'query' || page.id === 'dashboard'
  const showSampleRecords = ['customers', 'products', 'orders'].includes(page.id)

  useEffect(() => {
    function updatePage() {
      setPage(currentPage())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', updatePage)
    return () => window.removeEventListener('hashchange', updatePage)
  }, [])

  function openDatasetSummary(dataset) {
    setSelectedDataset(dataset)
    window.location.hash = '#dashboard'
  }

  async function removeDataset(id) {
    if (deletionPending.current) return false
    deletionPending.current = true
    setDeletingDataset(true)
    try {
      await deleteDataset(id)
      setSelectedDataset((current) => current?.id === id ? null : current)
      available.retry()
      return true
    } catch (error) {
      if (isUnavailableDataset(error)) available.retry()
      throw error
    } finally {
      deletionPending.current = false
      setDeletingDataset(false)
    }
  }

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[220px_minmax(0,1fr)] xl:grid-cols-[234px_minmax(0,1fr)]">
      <Sidebar pages={pages} currentId={page.id} />
      <div className="min-w-0">
        <header className="border-b border-edge bg-white">
          <div className="mx-auto flex min-h-[62px] max-w-[1480px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-7 lg:px-9">
            <span className="text-sm font-semibold text-ink">Analytics workspace</span>
            <DatasetSelector selected={selectedDataset} available={available} onSelect={setSelectedDataset} />
          </div>
        </header>

        <main id="main-content" className="mx-auto max-w-[1480px] px-4 pt-6 pb-12 sm:px-7 sm:pt-8 lg:px-9">
          <div className="mb-6">
            <h1 className="text-[1.85rem] leading-tight font-bold tracking-[-0.045em] text-ink sm:text-[2.15rem]">
              {page.label}
            </h1>
            <p className="mt-2 text-sm leading-6 text-muted">
              {page.id === 'dashboard' && selectedDataset ? 'See what is in your uploaded file and where information is missing.' : page.description}
            </p>
            {selectedDataset && showSampleRecords && (
              <p className="mt-1 text-sm text-muted">This page uses the Sample Database.</p>
            )}
          </div>

          {page.id === 'dashboard' && selectedDataset && (
            <CsvDatasetDashboard key={selectedDataset.id} datasetId={selectedDataset.id} onUnavailable={available.retry} />
          )}
          {page.id === 'dashboard' && !selectedDataset && (
            <>
              <Overview />
              <Suspense fallback={<div className="mb-6"><LoadingMessage>Loading sales analytics…</LoadingMessage></div>}>
                <Analytics />
              </Suspense>
            </>
          )}
          <div hidden={!showWorkspace}>
            <QueryWorkspace
              key={selectedDataset?.id ?? 'sample'}
              dataset={selectedDataset}
              onUnavailable={available.retry}
            />
          </div>
          {page.id === 'upload' && <UploadDataset onImport={available.retry} onOpenSummary={openDatasetSummary} />}
          {page.id === 'datasets' && (
            <DatasetManagement available={available} activeId={selectedDataset?.id} deleting={deletingDataset} onDelete={removeDataset} />
          )}
          {showSampleRecords && <RecordsPage key={page.id} collection={page.id} title={page.label} />}
        </main>
      </div>
    </div>
  )
}
