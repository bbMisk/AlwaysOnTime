import { useEffect, useRef, useState } from 'react';
import { Crosshair, Landmark, Loader2, MapPin, TrainFront, X } from 'lucide-react';
import { api } from '../../api/client';
import type { EndpointValue } from '../../store/useAppStore';
import type { LocationSuggestion } from '../../types/api';
import { SubwayBullet } from '../common/SubwayBullet';

interface LocationComboboxProps {
  id: string;
  value: EndpointValue;
  onChange: (val: EndpointValue) => void;
  placeholder: string;
  markerVariant: 'origin' | 'destination';
}

export function LocationCombobox({
  id,
  value,
  onChange,
  placeholder,
  markerVariant,
}: LocationComboboxProps) {
  const [results, setResults] = useState<LocationSuggestion[]>([]);
  const [open, setOpen] = useState(false);
  const [activeIdx, setActiveIdx] = useState(-1);
  const [locating, setLocating] = useState(false);
  const timerRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => {
      document.removeEventListener('mousedown', onDocClick);
      if (timerRef.current) window.clearTimeout(timerRef.current);
      abortRef.current?.abort();
    };
  }, []);

  const triggerSearch = (text: string) => {
    if (timerRef.current) window.clearTimeout(timerRef.current);
    abortRef.current?.abort();
    const trimmed = text.trim();
    if (trimmed.length < 2) {
      setResults([]);
      setOpen(false);
      return;
    }
    timerRef.current = window.setTimeout(async () => {
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      try {
        const items = await api.searchLocations(trimmed, ctrl.signal);
        if (ctrl.signal.aborted) return;
        setResults(items);
        setActiveIdx(-1);
        setOpen(items.length > 0);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setResults([]);
      }
    }, 130);
  };

  const selectItem = (item: LocationSuggestion) => {
    onChange({ label: item.display_name, lat: item.latitude, lon: item.longitude });
    setOpen(false);
    setActiveIdx(-1);
  };

  const handleLocate = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const rev = await api.reverseGeocode(pos.coords.latitude, pos.coords.longitude);
          onChange({
            label: rev.display_name,
            lat: pos.coords.latitude,
            lon: pos.coords.longitude,
          });
        } catch {
          onChange({
            label: `${pos.coords.latitude.toFixed(4)}, ${pos.coords.longitude.toFixed(4)}`,
            lat: pos.coords.latitude,
            lon: pos.coords.longitude,
          });
        } finally {
          setLocating(false);
        }
      },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 8000 }
    );
  };

  return (
    <div ref={wrapRef} className="relative">
      <div
        className="flex items-center gap-2.5 h-10 px-3 rounded-lg transition-colors"
        style={{
          background: 'var(--surface-muted)',
          border: '1px solid var(--line)',
        }}
      >
        <span
          className={`shrink-0 ${markerVariant === 'origin' ? 'w-2.5 h-2.5 rounded-full' : 'w-2.5 h-2.5 rounded-[2px]'}`}
          style={{ background: markerVariant === 'origin' ? 'var(--emerald)' : 'var(--crimson)' }}
          aria-hidden="true"
        />

        <input
          id={id}
          type="text"
          value={value.label}
          placeholder={placeholder}
          autoComplete="off"
          role="combobox"
          aria-expanded={open}
          aria-controls={`${id}-listbox`}
          onChange={(e) => {
            onChange({ label: e.target.value });
            triggerSearch(e.target.value);
          }}
          onFocus={() => {
            if (results.length > 0) setOpen(true);
          }}
          onKeyDown={(e) => {
            if (!open || results.length === 0) return;
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setActiveIdx((i) => (i + 1) % results.length);
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setActiveIdx((i) => (i - 1 + results.length) % results.length);
            } else if (e.key === 'Enter' && activeIdx >= 0) {
              e.preventDefault();
              selectItem(results[activeIdx]);
            } else if (e.key === 'Escape') {
              setOpen(false);
            }
          }}
          className="flex-1 min-w-0 bg-transparent text-[13.5px] font-medium outline-none placeholder:text-[var(--ink-muted)]"
          style={{ color: 'var(--ink)' }}
        />

        {value.label ? (
          <button
            type="button"
            onClick={() => {
              onChange({ label: '' });
              setResults([]);
              setOpen(false);
            }}
            className="p-1 rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] cursor-pointer"
            aria-label="Clear input"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        ) : (
          <button
            type="button"
            onClick={handleLocate}
            disabled={locating}
            className="p-1 rounded hover:bg-[var(--surface-hover)] text-[var(--ink-muted)] hover:text-[var(--ink)] cursor-pointer"
            title="Use current GPS location"
            aria-label="Use current GPS location"
          >
            {locating ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Crosshair className="w-3.5 h-3.5" />
            )}
          </button>
        )}
      </div>

      {open && results.length > 0 && (
        <ul
          id={`${id}-listbox`}
          role="listbox"
          className="absolute left-0 right-0 top-[calc(100%+4px)] z-50 rounded-lg overflow-hidden max-h-64 overflow-y-auto rail-scroll"
          style={{
            background: 'var(--surface-solid)',
            border: '1px solid var(--line-strong)',
            boxShadow: 'var(--panel-shadow)',
          }}
        >
          {results.map((item, idx) => (
            <li
              key={`${item.kind}-${item.name}-${item.latitude}`}
              role="option"
              aria-selected={idx === activeIdx}
              onMouseDown={(e) => {
                e.preventDefault();
                selectItem(item);
              }}
              className="flex items-center justify-between gap-2 px-3 py-2 cursor-pointer transition-colors"
              style={{
                background: idx === activeIdx ? 'var(--surface-hover)' : 'transparent',
                borderBottom: idx < results.length - 1 ? '1px solid var(--line)' : 'none',
              }}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                {item.kind === 'station' ? (
                  <TrainFront className="w-3.5 h-3.5 shrink-0 text-[var(--ink-muted)]" />
                ) : item.kind === 'landmark' ? (
                  <Landmark className="w-3.5 h-3.5 shrink-0 text-[var(--ink-muted)]" />
                ) : (
                  <MapPin className="w-3.5 h-3.5 shrink-0 text-[var(--ink-muted)]" />
                )}
                <div className="min-w-0">
                  <div className="text-[13px] font-medium truncate" style={{ color: 'var(--ink)' }}>
                    {item.name}
                  </div>
                  <div className="text-[11px] truncate" style={{ color: 'var(--ink-muted)' }}>
                    {item.subtitle}
                  </div>
                </div>
              </div>
              {item.lines.length > 0 && (
                <div className="flex items-center gap-0.5 shrink-0">
                  {item.lines.slice(0, 4).map((line) => (
                    <SubwayBullet key={line} line={line} size="xs" />
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
