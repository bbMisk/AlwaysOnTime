import { formatLineLabel, getLineColor, getLineDisplayName } from '../../lib/mta';

interface SubwayBulletProps {
  line: string;
  size?: 'xs' | 'sm' | 'md' | 'lg';
  className?: string;
  decorative?: boolean;
}

const SIZE_MAP = {
  xs: 'w-[19px] h-[19px] text-[10px]',
  sm: 'w-6 h-6 text-[11px]',
  md: 'w-7 h-7 text-[13px]',
  lg: 'w-9 h-9 text-[16px]',
} as const;

const PILL_SIZE_MAP = {
  xs: 'h-[19px] px-1.5 text-[9px]',
  sm: 'h-6 px-2 text-[10px]',
  md: 'h-7 px-2.5 text-[11px]',
  lg: 'h-9 px-3 text-[13px]',
} as const;

export function SubwayBullet({
  line,
  size = 'md',
  className = '',
  decorative = false,
}: SubwayBulletProps) {
  const { bg, fg } = getLineColor(line);
  const label = formatLineLabel(line);
  const isWide = label.length > 2;

  return (
    <span
      className={`inline-flex items-center justify-center rounded-full font-bold leading-none shrink-0 select-none tracking-tight ${
        isWide ? PILL_SIZE_MAP[size] : SIZE_MAP[size]
      } ${className}`}
      style={{ backgroundColor: bg, color: fg }}
      aria-hidden={decorative ? true : undefined}
      aria-label={decorative ? undefined : getLineDisplayName(line)}
    >
      {label}
    </span>
  );
}
