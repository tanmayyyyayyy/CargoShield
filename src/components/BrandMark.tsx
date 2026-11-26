export function BrandMark({ className = '' }: { className?: string }) {
  return (
    <span className={`brand-mark ${className}`} aria-hidden="true">
      <svg viewBox="0 0 40 40" fill="none">
        <path d="M7 11.5 20 5l13 6.5v17L20 35 7 28.5v-17Z" />
        <path d="M7.5 12 20 18l12.5-6M20 18v16" />
        <path d="m15.5 24.5 3 3 6-7" />
      </svg>
    </span>
  )
}
