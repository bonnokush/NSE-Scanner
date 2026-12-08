export type ProviderId = "mock" | "angel_one" | "shoonya" | "upstox";

export interface Candle {
  minute_start: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  partial: boolean;
}

export interface StockMatch {
  symbol: string;
  exchange: string;
  series: string;
  ltp: number;
  market_cap_cr: number | null;
  lower_circuit_pct: number | null;
  upper_circuit_pct: number | null;
  candles: [Candle, Candle, Candle];
  matched_at: string;
  is_new: boolean;
}

export interface ProviderStatus {
  provider: ProviderId;
  connected: boolean;
  connecting: boolean;
  universe_total: number;
  universe_subscribed: number;
  universe_cap_note: string | null;
  last_scan_at: string | null;
  last_tick_at: string | null;
  warmup_minutes_remaining: number;
  error: string | null;
}

export interface ScannerSnapshot {
  status: ProviderStatus;
  market_open: boolean;
  server_time_ist: string;
  matches: StockMatch[];
}

export interface SavedProvidersInfo {
  angel_one: boolean;
  shoonya: boolean;
  upstox: boolean;
  angel_one_hint: string;
  shoonya_hint: string;
}

export const PROVIDER_LABELS: Record<ProviderId, string> = {
  mock: "Mock Simulator",
  angel_one: "Angel One SmartAPI",
  shoonya: "Shoonya (Finvasia)",
  upstox: "Upstox (Standard)"
};
