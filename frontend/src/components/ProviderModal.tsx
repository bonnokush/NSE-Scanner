import React, { useEffect, useState } from "react";
import { BrowserSimulator } from "../engine/browserSimulator";
import { ProviderId, SavedProvidersInfo, ScannerSnapshot } from "../types";

interface ProviderModalProps {
  isOpen: boolean;
  currentProvider: ProviderId;
  backendUrl: string;
  onChangeBackendUrl: (url: string) => void;
  onClose: () => void;
  onConnected: (snapshot: ScannerSnapshot) => void;
}

const PROVIDER_CARDS: { id: ProviderId; title: string; sub: string }[] = [
  { id: "mock", title: "Mock Simulator", sub: "Built-in · Works 24/7 · No login" },
  { id: "angel_one", title: "Angel One SmartAPI", sub: "Free · 3 sockets · All NSE EQ" },
  { id: "shoonya", title: "Shoonya (Finvasia)", sub: "Free · 1 socket · All NSE EQ" },
  { id: "upstox", title: "Upstox (Standard)", sub: "Free · Full mode (2,000 cap)" }
];

export const ProviderModal: React.FC<ProviderModalProps> = ({
  isOpen,
  currentProvider,
  backendUrl,
  onChangeBackendUrl,
  onClose,
  onConnected
}) => {
  const [selected, setSelected] = useState<ProviderId>(currentProvider);
  const [urlDraft, setUrlDraft] = useState(backendUrl);
  const [savedInfo, setSavedInfo] = useState<SavedProvidersInfo | null>(null);
  const [useSaved, setUseSaved] = useState(false);
  const [remember, setRemember] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Angel One fields
  const [angelClientCode, setAngelClientCode] = useState("");
  const [angelPin, setAngelPin] = useState("");
  const [angelApiKey, setAngelApiKey] = useState("");
  const [angelTotpSecret, setAngelTotpSecret] = useState("");

  // Shoonya fields
  const [shoonyaUserId, setShoonyaUserId] = useState("");
  const [shoonyaPassword, setShoonyaPassword] = useState("");
  const [shoonyaVendorCode, setShoonyaVendorCode] = useState("");
  const [shoonyaApiKey, setShoonyaApiKey] = useState("");
  const [shoonyaTotpSecret, setShoonyaTotpSecret] = useState("");

  // Upstox fields
  const [upstoxToken, setUpstoxToken] = useState("");
  const [upstoxApiKey, setUpstoxApiKey] = useState("");
  const [upstoxApiSecret, setUpstoxApiSecret] = useState("");

  const cleanBase = urlDraft.trim().replace(/\/+$/, "");

  useEffect(() => {
    if (!isOpen) return;
    setSelected(currentProvider);
    setUrlDraft(backendUrl);
    setError(null);
  }, [isOpen, currentProvider, backendUrl]);

  useEffect(() => {
    if (!isOpen || !cleanBase) {
      setSavedInfo(null);
      return;
    }
    fetch(`${cleanBase}/api/saved-providers`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data: SavedProvidersInfo | null) => setSavedInfo(data))
      .catch(() => setSavedInfo(null));
  }, [isOpen, cleanBase]);

  useEffect(() => {
    if (!savedInfo) {
      setUseSaved(false);
      return;
    }
    const hasSaved =
      (selected === "angel_one" && savedInfo.angel_one) ||
      (selected === "shoonya" && savedInfo.shoonya) ||
      (selected === "upstox" && savedInfo.upstox);
    setUseSaved(hasSaved);
  }, [selected, savedInfo]);

  if (!isOpen) return null;

  const handleConnect = async () => {
    setLoading(true);
    setError(null);
    onChangeBackendUrl(cleanBase);

    try {
      if (!cleanBase) {
        if (selected === "mock") {
          const sim = new BrowserSimulator();
          onConnected(sim.scanNow());
          onClose();
          return;
        }
        throw new Error(
          "Live broker feeds require the Python backend. Start run.bat / run.command and set Backend URL to http://127.0.0.1:8000."
        );
      }

      const payload: Record<string, unknown> = {
        provider: selected,
        remember
      };
      if (selected === "angel_one" && !useSaved) {
        payload.angel_one = {
          client_code: angelClientCode,
          pin: angelPin,
          api_key: angelApiKey,
          totp_secret: angelTotpSecret
        };
      } else if (selected === "shoonya" && !useSaved) {
        payload.shoonya = {
          user_id: shoonyaUserId,
          password: shoonyaPassword,
          vendor_code: shoonyaVendorCode,
          api_key: shoonyaApiKey,
          totp_secret: shoonyaTotpSecret
        };
      } else if (selected === "upstox" && !useSaved) {
        payload.upstox = {
          access_token: upstoxToken,
          api_key: upstoxApiKey,
          api_secret: upstoxApiSecret
        };
      }

      const resp = await fetch(`${cleanBase}/api/connect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(body.detail || "Connection failed");
      }
      onConnected(body as ScannerSnapshot);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect");
    } finally {
      setLoading(false);
    }
  };

  const handleUpstoxOAuth = async () => {
    if (!cleanBase) {
      setError("Set Backend URL (e.g. http://127.0.0.1:8000) before starting Upstox OAuth.");
      return;
    }
    setError(null);
    try {
      const resp = await fetch(`${cleanBase}/api/upstox/oauth-url`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          api_key: upstoxApiKey,
          api_secret: upstoxApiSecret
        })
      });
      const body = await resp.json();
      if (!resp.ok) {
        throw new Error(body.detail || "Failed to generate OAuth URL");
      }
      window.open(body.url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "OAuth error");
    }
  };

  const handleClearSaved = async () => {
    if (selected === "mock" || !cleanBase) return;
    await fetch(`${cleanBase}/api/saved-providers/${selected}`, { method: "DELETE" });
    setUseSaved(false);
    const refreshed = await fetch(`${cleanBase}/api/saved-providers`).then((r) => r.json());
    setSavedInfo(refreshed);
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Select Data Provider">
      <div className="modal-sheet">
        <div className="modal-header">
          <h2>Select Data Provider</h2>
          <button className="pill-btn icon-only" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>

        <div className="modal-body">
          <div className="field-group">
            <label>Backend Server URL (optional for Mock; required for live brokers)</label>
            <input
              className="field-input"
              value={urlDraft}
              onChange={(e) => setUrlDraft(e.target.value)}
              placeholder="Leave empty for standalone Browser Simulator, or http://127.0.0.1:8000"
            />
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 2 }}>
              <button
                type="button"
                className="pill-btn"
                style={{ padding: "5px 11px", fontSize: "0.76rem" }}
                onClick={() => setUrlDraft("")}
              >
                Standalone Browser Simulator
              </button>
              <button
                type="button"
                className="pill-btn"
                style={{ padding: "5px 11px", fontSize: "0.76rem" }}
                onClick={() => setUrlDraft("http://127.0.0.1:8000")}
              >
                Local Backend (127.0.0.1:8000)
              </button>
            </div>
          </div>

          <div className="provider-list">
            {PROVIDER_CARDS.map((card) => (
              <button
                key={card.id}
                type="button"
                className={`provider-option ${selected === card.id ? "selected" : ""}`}
                onClick={() => {
                  setSelected(card.id);
                  setError(null);
                }}
              >
                <div className="provider-option-title">{card.title}</div>
                <div className="provider-option-sub">{card.sub}</div>
              </button>
            ))}
          </div>

          {selected === "mock" && (
            <div className="info-banner">
              Simulates ~2,248 NSE EQ stocks with live 1-minute red/green candles so you can test anytime—even standalone on GitHub Pages.
            </div>
          )}

          {selected !== "mock" && useSaved && (
            <div className="info-banner">
              Saved local credentials found
              {selected === "angel_one" && savedInfo?.angel_one_hint ? ` (${savedInfo.angel_one_hint})` : ""}
              {selected === "shoonya" && savedInfo?.shoonya_hint ? ` (${savedInfo.shoonya_hint})` : ""}
              . Click Connect to use them, or{" "}
              <button
                type="button"
                onClick={() => setUseSaved(false)}
                style={{
                  background: "none",
                  border: "none",
                  color: "inherit",
                  textDecoration: "underline",
                  cursor: "pointer",
                  font: "inherit",
                  padding: 0
                }}
              >
                enter new credentials
              </button>{" "}
              /{" "}
              <button
                type="button"
                onClick={handleClearSaved}
                style={{
                  background: "none",
                  border: "none",
                  color: "inherit",
                  textDecoration: "underline",
                  cursor: "pointer",
                  font: "inherit",
                  padding: 0
                }}
              >
                clear saved
              </button>
              .
            </div>
          )}

          {selected === "angel_one" && !useSaved && (
            <>
              <div className="field-group">
                <label>Client Code</label>
                <input
                  className="field-input"
                  value={angelClientCode}
                  onChange={(e) => setAngelClientCode(e.target.value)}
                  placeholder="A1234567"
                />
              </div>
              <div className="field-group">
                <label>MPIN / PIN</label>
                <input
                  className="field-input"
                  type="password"
                  value={angelPin}
                  onChange={(e) => setAngelPin(e.target.value)}
                  placeholder="••••"
                />
              </div>
              <div className="field-group">
                <label>SmartAPI Key</label>
                <input
                  className="field-input"
                  value={angelApiKey}
                  onChange={(e) => setAngelApiKey(e.target.value)}
                  placeholder="Your Angel One API Key"
                />
              </div>
              <div className="field-group">
                <label>TOTP Secret (Base32)</label>
                <input
                  className="field-input"
                  type="password"
                  value={angelTotpSecret}
                  onChange={(e) => setAngelTotpSecret(e.target.value)}
                  placeholder="Base32 secret from SmartAPI TOTP setup"
                />
              </div>
            </>
          )}

          {selected === "shoonya" && !useSaved && (
            <>
              <div className="field-group">
                <label>User ID</label>
                <input
                  className="field-input"
                  value={shoonyaUserId}
                  onChange={(e) => setShoonyaUserId(e.target.value)}
                  placeholder="FA12345"
                />
              </div>
              <div className="field-group">
                <label>Password</label>
                <input
                  className="field-input"
                  type="password"
                  value={shoonyaPassword}
                  onChange={(e) => setShoonyaPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </div>
              <div className="field-group">
                <label>Vendor Code</label>
                <input
                  className="field-input"
                  value={shoonyaVendorCode}
                  onChange={(e) => setShoonyaVendorCode(e.target.value)}
                  placeholder="FA12345_U"
                />
              </div>
              <div className="field-group">
                <label>API Secret / Key</label>
                <input
                  className="field-input"
                  type="password"
                  value={shoonyaApiKey}
                  onChange={(e) => setShoonyaApiKey(e.target.value)}
                  placeholder="Shoonya API secret key"
                />
              </div>
              <div className="field-group">
                <label>TOTP Secret (Base32)</label>
                <input
                  className="field-input"
                  type="password"
                  value={shoonyaTotpSecret}
                  onChange={(e) => setShoonyaTotpSecret(e.target.value)}
                  placeholder="Base32 TOTP secret"
                />
              </div>
            </>
          )}

          {selected === "upstox" && !useSaved && (
            <>
              <div className="info-banner">
                Upstox Market Data V3 Full mode caps subscriptions at 2,000 NSE EQ stocks. Paste your daily Access Token below, or use API Key + Secret for 1-click OAuth.
              </div>
              <div className="field-group">
                <label>Daily Access Token</label>
                <input
                  className="field-input"
                  type="password"
                  value={upstoxToken}
                  onChange={(e) => setUpstoxToken(e.target.value)}
                  placeholder="eyJ0eXAiOiJKV1QiLC..."
                />
              </div>
              <div className="field-group">
                <label>Or API Key (for OAuth login)</label>
                <input
                  className="field-input"
                  value={upstoxApiKey}
                  onChange={(e) => setUpstoxApiKey(e.target.value)}
                  placeholder="Optional if pasting token"
                />
              </div>
              <div className="field-group">
                <label>API Secret (for OAuth login)</label>
                <input
                  className="field-input"
                  type="password"
                  value={upstoxApiSecret}
                  onChange={(e) => setUpstoxApiSecret(e.target.value)}
                  placeholder="Optional if pasting token"
                />
              </div>
              {upstoxApiKey && upstoxApiSecret && (
                <button type="button" className="pill-btn tonal" onClick={handleUpstoxOAuth}>
                  Open Upstox Browser Login
                </button>
              )}
            </>
          )}

          {selected !== "mock" && !useSaved && cleanBase && (
            <div className="check-row">
              <label>
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                />
                Save locally on backend (.local_creds.json)
              </label>
            </div>
          )}

          {error && <div className="error-banner">{error}</div>}
        </div>

        <div className="modal-footer">
          <button type="button" className="pill-btn" onClick={onClose} disabled={loading}>
            Cancel
          </button>
          <button type="button" className="pill-btn primary" onClick={handleConnect} disabled={loading}>
            {loading ? "Connecting..." : "Connect"}
          </button>
        </div>
      </div>
    </div>
  );
};
