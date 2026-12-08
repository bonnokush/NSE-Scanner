import { Candle, ScannerSnapshot, StockMatch } from "../types";

const CORE_NSE_SYMBOLS: [string, number][] = [
  ["RELIANCE", 2520.0], ["TCS", 3980.0], ["HDFCBANK", 1685.0], ["INFY", 1840.0],
  ["ICICIBANK", 1295.0], ["SBIN", 825.0], ["ITC", 478.0], ["LT", 3610.0],
  ["AXISBANK", 1165.0], ["MARUTI", 11850.0], ["SUNPHARMA", 1790.0], ["WIPRO", 565.0],
  ["BAJFINANCE", 6890.0], ["TITAN", 3420.0], ["ADANIPORTS", 1340.0], ["COALINDIA", 432.0],
  ["TATACHEM", 1048.0], ["KPITTECH", 1425.0], ["CDSL", 1695.0], ["TRENT", 6410.0],
  ["BEL", 298.0], ["HAL", 4390.0], ["DIXON", 14920.0], ["PERSISTENT", 5840.0],
  ["POLYCAB", 6720.0], ["MCX", 5980.0], ["BSE", 4610.0], ["IRCTC", 815.0],
  ["SUZLON", 64.5], ["NHPC", 84.2], ["ZOMATO", 268.0], ["PAYTM", 895.0]
];

function buildUniverse(total = 2248): [string, number][] {
  const universe: [string, number][] = [...CORE_NSE_SYMBOLS];
  const prefixes = ["INDO", "BHARAT", "SHRI", "MAHA", "SURYA", "ZEN", "APEX", "NAV", "KAVERI", "DECCAN", "ORIENT", "PRIME"];
  const suffixes = ["IND", "TECH", "CHEM", "PHARMA", "AUTO", "FIN", "STEEL", "POWER", "TEXT", "AGRO", "INFRA", "CAST"];
  const seen = new Set(universe.map(([s]) => s));
  let idx = 1;
  while (universe.length < total) {
    const sym = `${prefixes[idx % prefixes.length]}${suffixes[Math.floor(idx / prefixes.length) % suffixes.length]}${idx}`;
    if (!seen.has(sym)) {
      seen.add(sym);
      const px = Number((45 + ((idx * 137) % 3900) + ((idx % 97) / 100)).toFixed(2));
      universe.push([sym, px]);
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
    this.bars.clear();

    for (const [sym, px] of this.universe) {
      this.prices.set(sym, px);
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
      // Pick 2..5 random targets from top 120 symbols for the new minute
      const pool = this.universe.slice(0, 120).map(([s]) => s);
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
