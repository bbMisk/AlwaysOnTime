import { useState } from 'react';
import { Bookmark, ChevronDown, ChevronUp, Compass, Radio } from 'lucide-react';
import { t } from '../../lib/i18n';
import { type RailTab, useAppStore } from '../../store/useAppStore';
import { FavoritesPanel } from '../favorites/FavoritesPanel';
import { LiveNetworkPanel } from '../live/LiveNetworkPanel';
import { SubwayMap } from '../map/SubwayMap';
import { PlannerPanel } from '../planner/PlannerPanel';
import { StationDrawer } from '../station/StationDrawer';
import { MapHud } from './MapHud';

export function AppShell() {
  const { locale, activeTab, selectedStationId, setActiveTab } = useAppStore();
  const [mobileCollapsed, setMobileCollapsed] = useState(false);

  const tabs: Array<{ id: RailTab; label: string; icon: typeof Compass }> = [
    { id: 'plan', label: t(locale, 'plan'), icon: Compass },
    { id: 'live', label: t(locale, 'live'), icon: Radio },
    { id: 'saved', label: t(locale, 'saved'), icon: Bookmark },
  ];

  return (
    <div className="relative w-full h-full overflow-hidden">
      {/* 100vw × 100vh WebGL NYC Subway Map Canvas */}
      <SubwayMap />

      {/* Minimal Top-Right Floating Map Controls */}
      <MapHud />

      {/* Docked Editorial Floating Command Rail (Desktop Left / Mobile Bottom Sheet) */}
      <aside
        aria-label="AlwaysOnTime Transit Console"
        className={`glass-panel fixed z-30 flex flex-col overflow-hidden transition-all duration-200
          left-0 right-0 bottom-0 rounded-t-2xl
          md:top-3.5 md:left-3.5 md:bottom-3.5 md:right-auto md:w-[408px] md:rounded-2xl
          ${mobileCollapsed ? 'h-[62px] md:h-auto' : 'max-h-[76vh] md:max-h-none'}`}
      >
        {/* Rail Header: Brand + Segmented Nav */}
        <header
          className="px-4 pt-3.5 pb-3 shrink-0 space-y-2.5"
          style={{ borderBottom: '1px solid var(--line)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div
                className="w-6 h-6 rounded-md flex items-center justify-center text-[12px] font-bold tracking-tight"
                style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
              >
                A
              </div>
              <div className="flex items-baseline gap-1.5">
                <span className="text-[14.5px] font-bold tracking-tight">AlwaysOnTime</span>
                <span className="text-[10.5px] font-medium text-[var(--ink-muted)]">NYC</span>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setMobileCollapsed(!mobileCollapsed)}
              className="md:hidden p-1.5 rounded-lg hover:bg-[var(--surface-hover)] text-[var(--ink-secondary)] cursor-pointer"
              aria-label={mobileCollapsed ? 'Expand panel' : 'Collapse panel'}
            >
              {mobileCollapsed ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
            </button>
          </div>

          {/* 3-Tab Segmented Navigation */}
          {!mobileCollapsed && (
            <nav
              aria-label="Primary Views"
              className="grid grid-cols-3 p-0.5 rounded-lg"
              style={{ background: 'var(--surface-muted)', border: '1px solid var(--line)' }}
            >
              {tabs.map((tab) => {
                const Icon = tab.icon;
                const active = activeTab === tab.id && selectedStationId === null;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() => setActiveTab(tab.id)}
                    className="py-1.5 rounded-md text-[12px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer transition-colors"
                    style={{
                      background: active ? 'var(--surface-solid)' : 'transparent',
                      color: active ? 'var(--ink)' : 'var(--ink-muted)',
                      boxShadow: active ? '0 1px 2px rgba(0,0,0,0.06)' : 'none',
                    }}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    <span>{tab.label}</span>
                  </button>
                );
              })}
            </nav>
          )}
        </header>

        {/* Scrollable Rail Body */}
        {!mobileCollapsed && (
          <div className="flex-1 overflow-y-auto rail-scroll p-4">
            {selectedStationId !== null ? (
              <StationDrawer stationId={selectedStationId} />
            ) : activeTab === 'plan' ? (
              <PlannerPanel />
            ) : activeTab === 'live' ? (
              <LiveNetworkPanel />
            ) : (
              <FavoritesPanel />
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
