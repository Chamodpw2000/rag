/** Insurellm logo: a shield with a check, plus the wordmark. */
export default function BrandMark({ tone = 'light' }: { tone?: 'light' | 'dark' }) {
  const text = tone === 'light' ? 'text-white' : 'text-navy-900'
  return (
    <div className="flex items-center gap-2.5">
      <svg width="34" height="34" viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
        <defs>
          <linearGradient id="brand-shield" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#2dd4bf" />
            <stop offset="1" stopColor="#0d9488" />
          </linearGradient>
        </defs>
        <path d="M16 2.5 4.5 7v8.2c0 7 4.9 12.4 11.5 14.3 6.6-1.9 11.5-7.3 11.5-14.3V7L16 2.5Z" fill="url(#brand-shield)" />
        <path d="m10.5 16.2 3.8 3.8 7.4-7.6" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="leading-tight">
        <div className={`text-lg font-bold tracking-tight ${text}`}>
          Insure<span className="text-teal-400">llm</span>
        </div>
        <div className={`text-[11px] font-medium uppercase tracking-[0.14em] ${tone === 'light' ? 'text-slate-400' : 'text-slate-500'}`}>
          Knowledge Assistant
        </div>
      </div>
    </div>
  )
}
