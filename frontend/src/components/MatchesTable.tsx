import React, { useMemo, useState } from "react";
import { Candle, ProviderStatus, StockMatch } from "../types";

interface MatchesTableProps {
  matches: StockMatch[];
  status: ProviderStatus;
  soundEnabled: boolean;
  onToggleSound: () => void;
}

function formatMinute(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "--:--";
  return dt.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour12: false,
    hour: "2-digit",
    minute: "2-digit"
  });
}

function formatVolume(vol: number): string {
  if (vol >= 1000) {
    return `${(vol / 1000).toFixed(1)}k`;
  }
  return vol.toLocaleString("en-IN");
}

function exportCsv(matches: StockMatch[]): void {
  const header = [
    "Symbol",
    "Exchange",
    "Series",
    "LTP",
    "MarketCapCr",
    "LowerCircuitPct",
    "UpperCircuitPct",
    "C1_Min",
    "C1_Open",
    "C1_Close",
    "C1_Vol",
    "C2_Min",
    "C2_Open",
    "C2_Close",
    "C2_Vol",
    "C3_Min",
    "C3_Open",
    "C3_Close",
    "C3_Vol",
    "MatchedAt"
  ];
  const rows = matches.map((m) => {
    const [c1, c2, c3] = m.candles;
    return [
      m.symbol,
      m.exchange,
      m.series,
      m.ltp.toFixed(2),
      m.market_cap_cr != null ? m.market_cap_cr.toFixed(0) : "",
      m.lower_circuit_pct != null ? m.lower_circuit_pct.toFixed(1) : "",
      m.upper_circuit_pct != null ? m.upper_circuit_pct.toFixed(1) : "",
      formatMinute(c1.minute_start),
      c1.open.toFixed(2),
      c1.close.toFixed(2),
      c1.volume,
      formatMinute(c2.minute_start),
      c2.open.toFixed(2),
      c2.close.toFixed(2),
      c2.volume,
      formatMinute(c3.minute_start),
      c3.open.toFixed(2),
      c3.close.toFixed(2),
      c3.volume,
      m.matched_at
    ].join(",");
  });
  const blob = new Blob([[header.join(","), ...rows].join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `nse-scanner-matches-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

const CandleBadge: React.FC<{ candle: Candle }> = ({ candle }) => (
  <div className="candle-pill">
    <span className="candle-pill-price mono">
      {candle.open.toFixed(2)} → {candle.close.toFixed(2)}
    </span>
    <span className="candle-pill-meta mono">
      {formatMinute(candle.minute_start)} · Vol {formatVolume(candle.volume)}
    </span>
  </div>
);

export const MatchesTable: React.FC<MatchesTableProps> = ({
  matches,
  status,
  soundEnabled,
  onToggleSound
}) => {
  const [searchQuery, setSearchQuery] = useState("");
  const normalizedQuery = searchQuery.trim().toUpperCase();

  const filteredMatches = useMemo(() => {
    if (!normalizedQuery) return matches;
    return matches.filter((m) => m.symbol.toUpperCase().includes(normalizedQuery));
  }, [matches, normalizedQuery]);

  return (
    <main className="pixel-card">
      <div className="card-header">
        <div className="card-title-group">
          <h1>Matching Stocks</h1>
          <p>
            NSE EQ stocks · 3 consecutive red 1m candles (each volume &lt; 100,000) · Market Cap ≥ ₹10,000 Cr · LC &amp; UC ≥ 10%
          </p>
        </div>
        <div className="card-actions">
          <div className="search-pill">
            <span className="search-icon" aria-hidden="true">⌕</span>
            <input
              type="text"
              className="search-input"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Find stock (e.g. TATA)..."
              aria-label="Search matching stocks"
            />
            {searchQuery && (
              <button
                type="button"
                className="search-clear"
                onClick={() => setSearchQuery("")}
                aria-label="Clear search"
              >
                ✕
              </button>
            )}
          </div>
          <button
            className={`pill-btn ${soundEnabled ? "tonal" : ""}`}
            onClick={onToggleSound}
            title="Toggle chime when new stocks match"
          >
            <span>{soundEnabled ? "♪ Sound: On" : "♪ Sound: Off"}</span>
          </button>
          <button
            className="pill-btn"
            onClick={() => exportCsv(filteredMatches)}
            disabled={filteredMatches.length === 0}
          >
            Export CSV
          </button>
        </div>
      </div>

      {matches.length === 0 ? (
        <div className="empty-state">
          <div className="empty-orb">◎</div>
          <h2>
            {status.connected
              ? "No matching stocks right now"
              : "Provider disconnected"}
          </h2>
          <p>
            {status.connected
              ? status.warmup_minutes_remaining > 0
                ? `Building the first 3 clean 1-minute candles (${status.warmup_minutes_remaining}m remaining)...`
                : `Scanned ${status.universe_subscribed.toLocaleString("en-IN")} NSE EQ stocks. Waiting for the next 1-minute candle close.`
              : "Click the provider pill in the top bar to start Mock Simulator or link Angel One, Shoonya, or Upstox."}
          </p>
        </div>
      ) : filteredMatches.length === 0 ? (
        <div className="empty-state">
          <div className="empty-orb">⌕</div>
          <h2>No match for &ldquo;{searchQuery.trim()}&rdquo;</h2>
          <p>
            No currently matching NSE EQ stock contains &ldquo;{normalizedQuery}&rdquo;.
          </p>
          <button type="button" className="pill-btn tonal" onClick={() => setSearchQuery("")}>
            Clear search
          </button>
        </div>
      ) : (
        <div className="table-wrap">
          <table className="matches-table">
            <thead>
              <tr>
                <th>Stock</th>
                <th>LTP</th>
                <th>Market Cap</th>
                <th>Circuits (LC / UC)</th>
                <th>Candle 1 (1m)</th>
                <th>Candle 2 (1m)</th>
                <th>Candle 3 (1m)</th>
                <th>Matched</th>
              </tr>
            </thead>
            <tbody>
              {filteredMatches.map((item) => (
                <tr key={item.symbol} className={item.is_new ? "row-new" : ""}>
                  <td>
                    <div className="stock-name">
                      <span>{item.symbol}</span>
                      {item.is_new && <span className="new-badge">NEW</span>}
                    </div>
                    <div className="stock-sub">
                      {item.exchange} · {item.series}
                    </div>
                  </td>
                  <td className="mono">₹{item.ltp.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                  <td className="mono">
                    {item.market_cap_cr != null
                      ? `₹${Math.round(item.market_cap_cr).toLocaleString("en-IN")} Cr`
                      : "—"}
                  </td>
                  <td className="mono">
                    {item.lower_circuit_pct != null && item.upper_circuit_pct != null
                      ? `-${item.lower_circuit_pct.toFixed(0)}% / +${item.upper_circuit_pct.toFixed(0)}%`
                      : "—"}
                  </td>
                  <td>
                    <CandleBadge candle={item.candles[0]} />
                  </td>
                  <td>
                    <CandleBadge candle={item.candles[1]} />
                  </td>
                  <td>
                    <CandleBadge candle={item.candles[2]} />
                  </td>
                  <td className="mono">{formatMinute(item.matched_at)} IST</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
};
