import React, { useCallback, useEffect, useRef, useState } from "react";
import { MatchesTable } from "./components/MatchesTable";
import { ProviderModal } from "./components/ProviderModal";
import { StatusChips } from "./components/StatusChips";
import { TopBar } from "./components/TopBar";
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

  useEffect(() => {
    fetch("/api/snapshot")
      .then((r) => r.json())
      .then((data: ScannerSnapshot) => applySnapshot(data))
      .catch(() => {});

    let ws: WebSocket | null = null;
    let timer: number | undefined;
    let closed = false;

    const connectWs = () => {
      if (closed) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${window.location.host}/ws/matches`);
      ws.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data) as ScannerSnapshot;
          applySnapshot(data);
        } catch {
          // ignore malformed frame
        }
      };
      ws.onclose = () => {
        if (!closed) {
          timer = window.setTimeout(connectWs, 2000);
        }
      };
      ws.onerror = () => {
        ws?.close();
      };
    };

    connectWs();
    return () => {
      closed = true;
      if (timer) window.clearTimeout(timer);
      ws?.close();
    };
  }, [applySnapshot]);

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const resp = await fetch("/api/refresh", { method: "POST" });
      if (resp.ok) {
        const data = (await resp.json()) as ScannerSnapshot;
        applySnapshot(data);
      }
    } finally {
      setRefreshing(false);
    }
  }, [applySnapshot]);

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
        onClose={() => setModalOpen(false)}
        onConnected={(next) => applySnapshot(next)}
      />
    </div>
  );
};

export default App;
