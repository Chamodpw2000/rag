import BrandMark from './BrandMark'

// What the knowledge base covers (knowledge-base/: company, products, contracts, employees).
const coverage = [
  { value: '8', label: 'Product platforms' },
  { value: '32', label: 'Client contracts' },
  { value: '32', label: 'Employee profiles' },
  { value: '4', label: 'Company guides' },
]

const products = [
  { name: 'Carllm', line: 'Auto insurance', color: 'bg-sky-400' },
  { name: 'Homellm', line: 'Home insurance', color: 'bg-amber-400' },
  { name: 'Lifellm', line: 'Life insurance', color: 'bg-rose-400' },
  { name: 'Healthllm', line: 'Health insurance', color: 'bg-emerald-400' },
  { name: 'Bizllm', line: 'Commercial insurance', color: 'bg-indigo-400' },
  { name: 'Markellm', line: 'Insurance marketplace', color: 'bg-fuchsia-400' },
  { name: 'Claimllm', line: 'Claims processing', color: 'bg-orange-400' },
  { name: 'Rellm', line: 'Enterprise reinsurance', color: 'bg-teal-400' },
]

export default function Sidebar() {
  return (
    <aside className="hidden lg:flex w-80 shrink-0 flex-col bg-navy-900 text-slate-300">
      <div className="px-6 pt-6 pb-5 border-b border-white/10">
        <BrandMark />
      </div>

      <div className="sidebar-scroll flex-1 min-h-0 overflow-y-auto px-6 py-5 space-y-7">
        <section>
          <h2 className="section-label">Knowledge base</h2>
          <dl className="grid grid-cols-2 gap-2.5">
            {coverage.map(c => (
              <div key={c.label} className="rounded-xl bg-white/5 ring-1 ring-white/10 px-3 py-2.5">
                <dd className="text-xl font-semibold text-white">{c.value}</dd>
                <dt className="text-xs text-slate-400">{c.label}</dt>
              </div>
            ))}
          </dl>
        </section>

        <section>
          <h2 className="section-label">Product lines</h2>
          <ul className="space-y-1">
            {products.map(p => (
              <li key={p.name} className="flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-white/5">
                <span className={`size-2 rounded-full ${p.color}`} aria-hidden="true" />
                <span className="text-sm font-medium text-white">{p.name}</span>
                <span className="ml-auto text-xs text-slate-400">{p.line}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-xl bg-teal-500/10 ring-1 ring-teal-400/20 p-4">
          <h2 className="text-sm font-semibold text-teal-300 mb-1.5">Answers you can verify</h2>
          <p className="text-xs leading-relaxed text-slate-300">
            Every answer is drawn from Insurellm&apos;s internal documents. Numbers like{' '}
            <span className="font-semibold text-white">[1]</span> point to the source. Expand a source under
            the answer to read the passage it is based on.
          </p>
        </section>
      </div>

      <div className="px-6 py-4 border-t border-white/10 text-[11px] text-slate-500">
        Internal use only · Insurellm, San Francisco
      </div>
    </aside>
  )
}
