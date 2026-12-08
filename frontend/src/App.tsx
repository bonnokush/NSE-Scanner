import React, { useCallback, useEffect, useRef, useState } from "react";
import { MatchesTable } from "./components/MatchesTable";
import { ProviderModal } from "./components/ProviderModal";
import { StatusChips } from "./components/StatusChips";
import { TopBar } from "./components/TopBar";
import { BrowserSimulator } from "./engine/browserSimulator";
import { ScannerSnapshot } from "./types";

function playPixelChime(): void {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    [659.25, 880].forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, now + idx * 0.09);
      gain.gain.setValueAtTime(0.06, now + idx * 0.09);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.09 + 0.22);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.09);
      osc.stop(now + idx * 0.09 + 0.23);
    });
  } catch {
    // Ignore autoplay restriction errors
  }
}

function getDefaultBackendUrl(): string {
  const saved = localStorage.getItem("nse-scanner-backend-url");
  if (saved !== null) return saved;
  if (typeof window !== "undefined" && window.location.hostname.endsWith("github.io")) {
    return "";
  }
  return typeof window !== "undefined" ? window.location.origin : "";
}

function toWsUrl(httpBase: string): string {
  const url = new URL(httpBase);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = `${url.pathname.replace(/\/+$/, "")}/ws/matches`;
  return url.toString();
}

const INITIAL_SNAPSHOT: ScannerSnapshot = {
  status: {
    provider: "mock",
    connected: false,
    connecting: true,
    universe_total: 0,
    universe_subscribed: 0,
    universe_cap_note: null,
    last_scan_at: null,
    last_tick_at: null,
    warmup_minutes_remaining: 0,
    error: null
  },
  market_open: false,
  server_time_ist: new Date().toISOString(),
  matches: []
};

export const App: React.FC = () => {
  const [snapshot, setSnapshot] = useState<ScannerSnapshot>(INITIAL_SNAPSHOT);
  const [backendUrl, setBackendUrl] = useState<string>(getDefaultBackendUrl);
  const [theme, setTheme] = useState<"light" | "dark">(() => {
    const saved = localStorage.getItem("nse-scanner-theme");
    return saved === "dark" ? "dark" : "light";
  });
  const [soundEnabled, setSoundEnabled] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const lastAlertedScanRef = useRef<string | null>(null);
  const soundEnabledRef = useRef(soundEnabled);
  soundEnabledRef.current = soundEnabled;
  const simulatorRef = useRef<BrowserSimulator | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("nse-scanner-theme", theme);
  }, [theme]);

  const applySnapshot = useCallback((next: ScannerSnapshot) => {
    setSnapshot(next);
    const scanTs = next.status.last_scan_at;
    if (
      soundEnabledRef.current &&
      scanTs &&
      scanTs !== lastAlertedScanRef.current &&
      next.matches.some((m) => m.is_new)
    ) {
      lastAlertedScanRef.current = scanTs;
      playPixelChime();
    } else if (scanTs) {
      lastAlertedScanRef.current = scanTs;
    }
  }, []);

  const handleBackendUrlChange = useCallback((nextUrl: string) => {
    const clean = nextUrl.trim().replace(/\/+$/, "");
    localStorage.setItem("nse-scanner-backend-url", clean);
    setBackendUrl(clean);
  }, []);

  useEffect(() => {
    const cleanBase = backendUrl.trim().replace(/\/+$/, "");
    let cancelled = false;

    if (!cleanBase) {
      if (!simulatorRef.current) {
        simulatorRef.current = new BrowserSimulator();
      }
      applySnapshot(simulatorRef.current.scanNow());
      const timer = window.setInterval(() => {
        if (!simulatorRef.current) return;
        simulatorRef.current.stepTick();
        applySnapshot(simulatorRef.current.scanNow());
      }, 2000);
      return () => {
        cancelled = true;
        window.clearInterval(timer);
      };
    }

    let ws: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let fallbackTimer: number | undefined;

    const startFallbackSim = (notice: string) => {
      if (cancelled || fallbackTimer) return;
      if (!simulatorRef.current) {
        simulatorRef.current = new BrowserSimulator();
      }
      const snap = simulatorRef.current.scanNow();
      snap.status.error = notice;
      applySnapshot(snap);
      fallbackTimer = window.setInterval(() => {
        if (!simulatorRef.current) return;
        simulatorRef.current.stepTick();
        const next = simulatorRef.current.scanNow();
        next.status.error = notice;
        applySnapshot(next);
      }, 2000);
    };

    fetch(`${cleanBase}/api/snapshot`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: ScannerSnapshot) => {
        if (!cancelled) applySnapshot(data);
      })
      .catch(() => {
        startFallbackSim(`Backend unreachable (${cleanBase}) — running Browser Simulator`);
      });

    const connectWs = () => {
      if (cancelled) return;
      try {
        ws = new WebSocket(toWsUrl(cleanBase));
        ws.onmessage = (evt) => {
          try {
            if (fallbackTimer) {
              window.clearInterval(fallbackTimer);
              fallbackTimer = undefined;
            }
            const data = JSON.parse(evt.data) as ScannerSnapshot;
            applySnapshot(data);
          } catch {
            // ignore malformed frame
          }
        };
        ws.onclose = () => {
          if (!cancelled) {
            reconnectTimer = window.setTimeout(connectWs, 3000);
          }
        };
        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        // invalid URL
      }
    };

    connectWs();
    return () => {
      cancelled = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      if (fallbackTimer) window.clearInterval(fallbackTimer);
      ws?.close();
    };
  }, [backendUrl, applySnapshot]);

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    const cleanBase = backendUrl.trim().replace(/\/+$/, "");
    try {
      if (!cleanBase) {
        if (!simulatorRef.current) {
          simulatorRef.current = new BrowserSimulator();
        }
        simulatorRef.current.stepTick();
        applySnapshot(simulatorRef.current.scanNow());
        return;
      }
      const resp = await fetch(`${cleanBase}/api/refresh`, { method: "POST" });
      if (resp.ok) {
        const data = (await resp.json()) as ScannerSnapshot;
        applySnapshot(data);
      }
    } catch {
      if (simulatorRef.current) {
        simulatorRef.current.stepTick();
        applySnapshot(simulatorRef.current.scanNow());
      }
    } finally {
      setRefreshing(false);
    }
  }, [backendUrl, applySnapshot]);

  return (
    <div className="app-shell">
      <TopBar
        status={snapshot.status}
        marketOpen={snapshot.market_open}
        serverTimeIst={snapshot.server_time_ist}
        theme={theme}
        refreshing={refreshing}
        onToggleTheme={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
        onOpenProviderModal={() => setModalOpen(true)}
        onRefresh={handleRefresh}
      />

      <StatusChips status={snapshot.status} matchCount={snapshot.matches.length} />

      <MatchesTable
        matches={snapshot.matches}
        status={snapshot.status}
        soundEnabled={soundEnabled}
        onToggleSound={() => setSoundEnabled((v) => !v)}
      />

      <ProviderModal
        isOpen={modalOpen}
        currentProvider={snapshot.status.provider}
        backendUrl={backendUrl}
        onChangeBackendUrl={handleBackendUrlChange}
        onClose={() => setModalOpen(false)}
        onConnected={(next) => applySnapshot(next)}
      />
    </div>
  );
};

export default App;
