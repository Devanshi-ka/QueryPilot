import { Database, Terminal } from 'lucide-react'

export default function Sidebar({ pages, currentId }) {
  return (
    <aside className="flex flex-col bg-sidebar px-4 py-4 text-white md:sticky md:top-0 md:h-dvh md:px-4 md:py-6">
      <a href="#dashboard" className="mb-4 flex w-fit items-center gap-3 rounded-lg px-1 md:mb-9 md:px-2">
        <span className="flex size-10 items-center justify-center rounded-xl bg-brand text-sidebar">
          <Terminal size={22} strokeWidth={2.4} aria-hidden="true" />
        </span>
        <span className="text-xl font-bold tracking-[-0.035em]">QueryPilot</span>
      </a>

      <nav aria-label="Main navigation" className="flex flex-wrap gap-1 md:flex-col">
        {pages.map(({ id, label, icon: Icon }) => (
          <a key={id} href={`#${id}`} aria-current={id === currentId ? 'page' : undefined} className="nav-link">
            <Icon size={17} strokeWidth={1.9} aria-hidden="true" />
            {label}
          </a>
        ))}
      </nav>

      <div className="mt-auto hidden items-center gap-3 border-t border-white/12 px-2 pt-5 md:flex">
        <span className="flex size-9 items-center justify-center rounded-lg bg-white/8 text-brand">
          <Database size={17} aria-hidden="true" />
        </span>
        <div>
          <p className="text-sm font-semibold">SQLite</p>
          <p className="mt-0.5 text-xs text-slate-300">Read-only workspace</p>
        </div>
      </div>
    </aside>
  )
}
