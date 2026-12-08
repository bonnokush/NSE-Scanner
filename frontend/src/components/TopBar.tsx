import React from "react";
import { PROVIDER_LABELS, ProviderStatus } from "../types";

interface TopBarProps {
  status: ProviderStatus;
  marketOpen: boolean;
  serverTimeIst: string;
  theme: "light" | "dark";
  refreshing: boolean;
  onToggleTheme: () => void;
  onOpenProviderModal: () => void;
  onRefresh: () => void;
}

function formatIstClock(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "--:--:--";
  return dt.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  });
}

export const TopBar: React.FC<TopBarProps> = ({
  status,
  marketOpen,
  serverTimeIst,
  theme,
  refreshing,
  onToggleTheme,
  onOpenProviderModal,
  onRefresh
}) => {
  const providerLabel = PROVIDER_LABELS[status.provider];
  const dotClass = status.connected ? "green" : status.connecting ? "amber" : "red";

  return (
    <header className="pixel-topbar">
      <div className="topbar-left">
        <div className="brand">
          <span className="brand-dot">N</span>
          <span>NSE Scanner</span>
        </div>

        <button className="pill-btn tonal" onClick={onOpenProviderModal} title="Switch data provider">
          <span className={`dot ${dotClass}`} />
          <span>{providerLabel}</span>
          <span aria-hidden="true">▾</span>
        </button>

        <button
          className="pill-btn primary"
          onClick={onRefresh}
          disabled={refreshing}
          title="Refresh scanner data"
        >
          <span aria-hidden="true">{refreshing ? "…" : "↻"}</span>
          <span>{refreshing ? "Refreshing" : "Refresh"}</span>
        </button>
      </div>

      <div className="topbar-right">
        <span className="status-chip">
          <span className={`dot ${marketOpen ? "green" : "amber"}`} />
          <span>{marketOpen ? "NSE Open" : "NSE Closed"}</span>
          <span className="mono">{formatIstClock(serverTimeIst)} IST</span>
        </span>

        <button
          className="pill-btn icon-only"
          onClick={onToggleTheme}
          title={theme === "light" ? "Switch to Pixel Dark" : "Switch to Pixel Light"}
          aria-label="Toggle theme"
        >
          {theme === "light" ? "◐" : "☀"}
        </button>
      </div>
    </header>
  );
};
