import React from "react";
import { ProviderStatus } from "../types";

interface StatusChipsProps {
  status: ProviderStatus;
  matchCount: number;
}

function formatTime(iso: string | null): string {
  if (!iso) return "Waiting...";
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

export const StatusChips: React.FC<StatusChipsProps> = ({ status, matchCount }) => {
  return (
    <section className="chip-strip" aria-label="Scanner status">
      <div className="status-chip">
        <span>Rule:</span>
        <strong>3 Red 1m · Vol &lt; 100k · MCap ≥ ₹10,000 Cr · LC/UC ≥ 10%</strong>
      </div>

      <div className="status-chip">
        <span>Universe:</span>
        <strong className="mono">
          {status.universe_subscribed.toLocaleString("en-IN")}
          {status.universe_total > 0 && status.universe_subscribed !== status.universe_total
            ? ` / ${status.universe_total.toLocaleString("en-IN")}`
            : ""}{" "}
          NSE EQ
        </strong>
      </div>

      <div className="status-chip">
        <span>Last Scan:</span>
        <strong className="mono">{formatTime(status.last_scan_at)}</strong>
      </div>

      <div className="status-chip blue">
        <span>Matches:</span>
        <strong className="mono">{matchCount}</strong>
      </div>

      {status.warmup_minutes_remaining > 0 && status.connected && (
        <div className="status-chip amber">
          <span>Warming up 1m bars:</span>
          <strong className="mono">{status.warmup_minutes_remaining}m left</strong>
        </div>
      )}

      {status.error && (
        <div className="status-chip red" title={status.error}>
          <span>Feed notice:</span>
          <strong>{status.error}</strong>
        </div>
      )}
    </section>
  );
};
