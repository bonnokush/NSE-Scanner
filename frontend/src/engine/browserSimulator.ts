import { Candle, ScannerSnapshot, StockMatch } from "../types";

const CORE_NSE_SYMBOLS: [string, number, number, number][] = [
  ["RELIANCE", 2520.0, 1795894, 10], ["TCS", 3980.0, 1440200, 10],
  ["HDFCBANK", 1685.0, 1285000, 10], ["INFY", 1840.0, 765400, 10],
  ["ICICIBANK", 1295.0, 912000, 10], ["SBIN", 825.0, 738000, 10],
  ["ITC", 478.0, 598000, 10], ["LT", 3610.0, 496000, 10],
  ["AXISBANK", 1165.0, 360000, 10], ["MARUTI", 11850.0, 372000, 10],
  ["SUNPHARMA", 1790.0, 429000, 10], ["WIPRO", 565.0, 296000, 10],
  ["BAJFINANCE", 6890.0, 427000, 10], ["TITAN", 3420.0, 304000, 10],
  ["ADANIPORTS", 1340.0, 289000, 10], ["COALINDIA", 432.0, 266000, 10],
  ["TATACHEM", 1048.0, 17810, 20], ["KPITTECH", 1425.0, 38420, 20],
  ["CDSL", 1695.0, 35210, 20], ["TRENT", 6410.0, 228000, 10],
  ["BEL", 298.0, 218000, 10], ["HAL", 4390.0, 293000, 10],
  ["DIXON", 14920.0, 89500, 10], ["PERSISTENT", 5840.0, 90800, 10],
  ["POLYCAB", 6720.0, 101000, 10], ["MCX", 5980.0, 30500, 20],
  ["BSE", 4610.0, 62400, 20], ["IRCTC", 815.0, 65200, 10],
  ["SUZLON", 64.5, 87900, 5], ["NHPC", 84.2, 84600, 10],
  ["ZOMATO", 268.0, 241000, 10], ["PAYTM", 895.0, 56900, 5]
];

function buildUniverse(total = 2248): [string, number, number, number][] {
  const universe: [string, number, number, number][] = [...CORE_NSE_SYMBOLS];
  const prefixes = ["INDO", "BHARAT", "SHRI", "MAHA", "SURYA", "ZEN", "APEX", "NAV", "KAVERI", "DECCAN", "ORIENT", "PRIME"];
  const suffixes = ["IND", "TECH", "CHEM", "PHARMA", "AUTO", "FIN", "STEEL", "POWER", "TEXT", "AGRO", "INFRA", "CAST"];
  const seen = new Set(universe.map(([s]) => s));
  let idx = 1;
  while (universe.length < total) {
    const sym = `${prefixes[idx % prefixes.length]}${suffixes[Math.floor(idx / prefixes.length) % suffixes.length]}${idx}`;
    if (!seen.has(sym)) {
      seen.add(sym);
      const px = Number((45 + ((idx * 137) % 3900) + ((idx % 97) / 100)).toFixed(2));
      const mcapCr = idx % 3 === 0 ? 11_000 + ((idx * 503) % 52_000) : 950 + ((idx * 179) % 8_400);
      const band = [5, 10, 20][idx % 3];
      universe.push([sym, px, mcapCr, band]);
    }
    idx += 1;
  }
  return universe;
}

function floorMinute(d: Date): Date {
  const out = new Date(d.getTime());
  out.setSeconds(0, 0);
  return out;
}

function isNseMarketOpenIst(now: Date): boolean {
  const istStr = now.toLocaleString("en-US", { timeZone: "Asia/Kolkata", hour12: false });
  const ist = new Date(istStr);
  const day = ist.getDay();
  if (day === 0 || day === 6) return false;
  const mins = ist.getHours() * 60 + ist.getMinutes();
  return mins >= 9 * 60 + 15 && mins < 15 * 60 + 30;
}

export class BrowserSimulator {
  private universe = buildUniverse(2248);
  private prices = new Map<string, number>();
  private meta = new Map<string, { mcapCr: number; bandPct: number }>();
  private bars = new Map<string, Candle[]>();
  private redTargets = new Set<string>(["TATACHEM", "KPITTECH", "CDSL"]);
  private previousMatched = new Set<string>();
  private lastScanAt: Date | null = null;
  private lastTickAt: Date | null = null;
  private lastMinuteMs = 0;

  constructor() {
    this.seedInitial();
  }

  private seedInitial(): void {
    const now = new Date();
    const curMin = floorMinute(now);
    this.lastMinuteMs = curMin.getTime();
    this.prices.clear();
    this.meta.clear();
    this.bars.clear();

    for (const [sym, px, mcapCr, bandPct] of this.universe) {
      this.prices.set(sym, px);
      this.meta.set(sym, { mcapCr, bandPct });
      this.bars.set(sym, []);
    }

    for (const offset of [4, 3, 2, 1]) {
      const barMin = new Date(curMin.getTime() - offset * 60_000);
      for (const [sym] of this.universe) {
        const o = this.prices.get(sym)!;
        let c: number;
        let vol: number;
        if (this.redTargets.has(sym) && offset <= 3) {
          c = Number(Math.max(1, o * (1 - (0.0012 + Math.random() * 0.0023))).toFixed(2));
          vol = Math.floor(8_000 + Math.random() * 60_000);
        } else {
          const isRed = Math.random() < 0.45;
          const delta = 0.0005 + Math.random() * 0.0035;
          c = Number(Math.max(1, o * (isRed ? 1 - delta : 1 + delta)).toFixed(2));
          vol = Math.floor(12_000 + Math.random() * 208_000);
        }
        const hi = Number((Math.max(o, c) * (1 + 0.0002 + Math.random() * 0.0012)).toFixed(2));
        const lo = Number((Math.min(o, c) * (1 - 0.0002 - Math.random() * 0.0012)).toFixed(2));
        this.prices.set(sym, c);
        this.bars.get(sym)!.push({
          minute_start: barMin.toISOString(),
          open: o,
          high: hi,
          low: lo,
          close: c,
          volume: vol,
          partial: false
        });
      }
    }
    this.lastTickAt = now;
    this.lastScanAt = now;
  }

  stepTick(): void {
    const now = new Date();
    const curMin = floorMinute(now);
    const curMinMs = curMin.getTime();

    if (curMinMs > this.lastMinuteMs) {
      const pool = this.universe
        .slice(0, 180)
        .filter(([_s, _px, mcap, band]) => mcap >= 10_000 && band >= 10)
        .map(([s]) => s);
      const nextTargets = new Set<string>();
      const count = 2 + Math.floor(Math.random() * 4);
      while (nextTargets.size < count && pool.length > 0) {
        nextTargets.add(pool[Math.floor(Math.random() * pool.length)]);
      }
      this.redTargets = nextTargets;
      this.lastMinuteMs = curMinMs;
      this.lastScanAt = now;
    }

    const batch = new Set<string>(this.redTargets);
    for (let i = 0; i < 180; i++) {
      batch.add(this.universe[Math.floor(Math.random() * this.universe.length)][0]);
    }

    for (const sym of batch) {
      const prev = this.prices.get(sym)!;
      const move = this.redTargets.has(sym)
        ? -(0.0002 + Math.random() * 0.0008)
        : (Math.random() - 0.5) * 0.0036;
      const nxt = Number(Math.max(1, prev * (1 + move)).toFixed(2));
      const tvol = this.redTargets.has(sym)
        ? Math.floor(400 + Math.random() * 3_100)
        : Math.floor(800 + Math.random() * 13_200);
      this.prices.set(sym, nxt);

      const symBars = this.bars.get(sym)!;
      const lastBar = symBars[symBars.length - 1];
      const curIso = curMin.toISOString();
      if (!lastBar || new Date(lastBar.minute_start).getTime() < curMinMs) {
        symBars.push({
          minute_start: curIso,
          open: nxt,
          high: nxt,
          low: nxt,
          close: nxt,
          volume: tvol,
          partial: false
        });
        if (symBars.length > 10) symBars.shift();
      } else if (lastBar.minute_start === curIso) {
        lastBar.high = Math.max(lastBar.high, nxt);
        lastBar.low = Math.min(lastBar.low, nxt);
        lastBar.close = nxt;
        lastBar.volume += tvol;
      }
    }

    this.lastTickAt = now;
  }

  scanNow(): ScannerSnapshot {
    const now = new Date();
    const curMinMs = floorMinute(now).getTime();
    const expectedLatestMs = curMinMs - 60_000;
    const matches: StockMatch[] = [];
    const nextMatchedSet = new Set<string>();

    for (const [sym] of this.universe) {
      const info = this.meta.get(sym);
      if (!info || info.mcapCr < 10_000 || info.bandPct < 9.75) continue;

      const completed = (this.bars.get(sym) || []).filter(
        (b) => new Date(b.minute_start).getTime() < curMinMs
      );
      if (completed.length < 3) continue;
      const c1 = completed[completed.length - 3];
      const c2 = completed[completed.length - 2];
      const c3 = completed[completed.length - 1];

      const t1 = new Date(c1.minute_start).getTime();
      const t2 = new Date(c2.minute_start).getTime();
      const t3 = new Date(c3.minute_start).getTime();

      if (t3 !== expectedLatestMs) continue;
      if (t2 - t1 !== 60_000 || t3 - t2 !== 60_000) continue;
      if (c1.partial || c2.partial || c3.partial) continue;
      if (!(c1.close < c1.open && c2.close < c2.open && c3.close < c3.open)) continue;
      if (!(c1.volume < 100_000 && c2.volume < 100_000 && c3.volume < 100_000)) continue;

      nextMatchedSet.add(sym);
      matches.push({
        symbol: sym,
        exchange: "NSE",
        series: "EQ",
        ltp: this.prices.get(sym) ?? c3.close,
        market_cap_cr: info.mcapCr,
        lower_circuit_pct: info.bandPct,
        upper_circuit_pct: info.bandPct,
        candles: [c1, c2, c3],
        matched_at: (this.lastScanAt || now).toISOString(),
        is_new: !this.previousMatched.has(sym)
      });
    }

    this.previousMatched = nextMatchedSet;
    this.lastScanAt = now;
    matches.sort((a, b) => a.symbol.localeCompare(b.symbol));

    return {
      status: {
        provider: "mock",
        connected: true,
        connecting: false,
        universe_total: this.universe.length,
        universe_subscribed: this.universe.length,
        universe_cap_note: "Browser Simulator (standalone static mode)",
        last_scan_at: this.lastScanAt.toISOString(),
        last_tick_at: (this.lastTickAt || now).toISOString(),
        warmup_minutes_remaining: 0,
        error: null
      },
      market_open: isNseMarketOpenIst(now),
      server_time_ist: now.toISOString(),
      matches
    };
  }
}
