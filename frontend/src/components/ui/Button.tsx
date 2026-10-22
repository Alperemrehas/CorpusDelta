import type { ButtonHTMLAttributes } from 'react'

type Variant = 'primary' | 'secondary' | 'danger' | 'quiet'
type Size = 'md' | 'sm'

const variants: Record<Variant, string> = {
  primary: 'border border-accent bg-accent text-white shadow-[0_1px_1px_rgb(16_24_40_/_0.06)] hover:border-accent-hover hover:bg-accent-hover',
  secondary: 'border border-border-strong bg-surface text-graphite shadow-[0_1px_1px_rgb(16_24_40_/_0.04)] hover:border-[#a9b2bd] hover:bg-surface-2',
  danger: 'border border-border-strong bg-surface text-removed hover:border-removed hover:bg-removed-tint',
  quiet: 'border border-transparent bg-transparent text-accent hover:bg-accent-tint',
}

const sizes: Record<Size, string> = {
  md: 'h-9 px-3.5 text-sm font-medium',
  sm: 'h-7 px-2.5 text-xs font-medium',
}

const quietSizes: Record<Size, string> = {
  md: 'h-8 -mx-2 px-2 text-sm font-medium',
  sm: 'h-6 -mx-1.5 px-1.5 text-xs font-medium',
}

export function Button({
  variant = 'secondary',
  size = 'md',
  type = 'button',
  wrap = false,
  className = '',
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; /** Allow long labels, such as example questions, to wrap. */ wrap?: boolean }) {
  const base = variant === 'quiet' ? quietSizes[size] : sizes[size]
  const sizing = wrap ? base.replace(/\bh-\d+\b/, '') : base
  return (
    <button
      className={`inline-flex items-center gap-1.5 rounded-control ${wrap ? 'h-auto min-h-8 min-w-0 whitespace-normal py-1 text-left' : 'shrink-0 justify-center whitespace-nowrap'} transition-colors duration-100 disabled:cursor-not-allowed disabled:border-border disabled:bg-surface-3 disabled:text-muted disabled:shadow-none ${variants[variant]} ${sizing} ${className}`}
      type={type}
      {...rest}
    />
  )
}
