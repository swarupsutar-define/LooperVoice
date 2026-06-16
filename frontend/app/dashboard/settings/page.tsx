"use client";

import { useState } from "react";
import useSWR from "swr";
import { authFetcher } from "@/lib/fetcher";
import { useAuth } from "@/lib/auth";
import { useToast } from "@/components/ToastStack";

// ── Types ─────────────────────────────────────────────────────────────────────
type Setting = { key: string; value: string };
type SettingsProps = {
  settingMap: Record<string, string>;
  mutate: () => void;
  loaded: boolean;
};

// ── Tab definitions ───────────────────────────────────────────────────────────
const TABS = [
  { id: "general",       num: "01", label: "General",           icon: "fa-sliders" },
  { id: "registry-api",  num: "02", label: "Registry API",      icon: "fa-table-list" },
  { id: "twilio",        num: "03", label: "Twilio Config",     icon: "fa-phone-volume" },
  { id: "tts",           num: "04", label: "TTS Config",        icon: "fa-volume-high" },
  { id: "stt",           num: "05", label: "STT Config",        icon: "fa-microphone" },
  { id: "notifications", num: "06", label: "Notifications",     icon: "fa-bell" },
  { id: "api-keys",      num: "07", label: "API Keys & Secrets",icon: "fa-key" },
];

// ── Reusable secret input (masked + eye + copy) ───────────────────────────────
function SecretField({
  label,
  value,
  onChange,
  disabled,
  placeholder = "••••••••••••••••••••••••••••",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  disabled?: boolean;
  placeholder?: string;
}) {
  const [visible, setVisible] = useState(false);
  const [copied, setCopied] = useState(false);

  function handleCopy() {
    if (!value) return;
    navigator.clipboard.writeText(value).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  }

  return (
    <div className="settings-form-field full">
      <span className="settings-field-label">{label}</span>
      <div className="secret-input-wrap">
        <input
          className="input secret-input"
          type={visible ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          disabled={disabled}
          autoComplete="off"
          spellCheck={false}
        />
        <div className="secret-input-actions">
          <button className="secret-btn" type="button" title={visible ? "Hide" : "Show"} onClick={() => setVisible((v) => !v)}>
            <i className={`fa-regular ${visible ? "fa-eye-slash" : "fa-eye"}`} />
          </button>
          <button className="secret-btn" type="button" title={copied ? "Copied!" : "Copy"} onClick={handleCopy}>
            <i className={`fa-regular ${copied ? "fa-circle-check" : "fa-copy"}`} style={copied ? { color: "var(--green)" } : {}} />
          </button>
        </div>
      </div>
    </div>
  );
}

// ── TTS / STT provider metadata ───────────────────────────────────────────────
const TTS_PROVIDERS = [
  { value: "cartesia",   label: "Cartesia" },
  { value: "openai",     label: "OpenAI" },
  { value: "elevenlabs", label: "ElevenLabs" },
];

const TTS_MODELS: Record<string, { value: string; label: string }[]> = {
  openai: [
    { value: "gpt-4o-mini-tts", label: "gpt-4o-mini-tts (Latest)" },
    { value: "tts-1-hd",        label: "tts-1-hd (High Quality)" },
    { value: "tts-1",           label: "tts-1 (Standard)" },
  ],
  cartesia: [
    { value: "sonic-2",            label: "Sonic 2 (Latest)" },
    { value: "sonic-2-2025-03-07", label: "Sonic 2 (2025-03-07)" },
  ],
  elevenlabs: [
    { value: "eleven_turbo_v2",        label: "Turbo v2 (Fast)" },
    { value: "eleven_multilingual_v2", label: "Multilingual v2" },
    { value: "eleven_monolingual_v1",  label: "Monolingual v1" },
  ],
};

const OPENAI_TTS_VOICES_LEGACY = [
  { value: "alloy",   label: "Alloy" },
  { value: "ash",     label: "Ash" },
  { value: "coral",   label: "Coral" },
  { value: "echo",    label: "Echo" },
  { value: "fable",   label: "Fable" },
  { value: "nova",    label: "Nova" },
  { value: "onyx",    label: "Onyx" },
  { value: "sage",    label: "Sage" },
  { value: "shimmer", label: "Shimmer" },
];

const OPENAI_TTS_VOICES_GPT4O = [
  ...OPENAI_TTS_VOICES_LEGACY,
  { value: "ballad",  label: "Ballad" },
  { value: "verse",   label: "Verse" },
];

function openaiVoiceList(model: string) {
  return model.startsWith("gpt-4o") ? OPENAI_TTS_VOICES_GPT4O : OPENAI_TTS_VOICES_LEGACY;
}

const STT_PROVIDERS = [
  { value: "deepgram", label: "Deepgram" },
  { value: "openai",   label: "OpenAI (Whisper)" },
];

const STT_MODELS: Record<string, { value: string; label: string }[]> = {
  deepgram: [
    { value: "nova-3",           label: "Nova 3 (Latest)" },
    { value: "nova-2",           label: "Nova 2" },
    { value: "nova-2-phonecall", label: "Nova 2 Phone Call" },
    { value: "enhanced",         label: "Enhanced" },
    { value: "base",             label: "Base" },
  ],
  openai: [
    { value: "whisper-1", label: "Whisper 1" },
  ],
};

const STT_LANGUAGES = [
  { value: "en",    label: "English (en)" },
  { value: "en-US", label: "English US (en-US)" },
  { value: "en-GB", label: "English UK (en-GB)" },
  { value: "es",    label: "Spanish (es)" },
  { value: "fr",    label: "French (fr)" },
  { value: "de",    label: "German (de)" },
  { value: "ja",    label: "Japanese (ja)" },
  { value: "pt",    label: "Portuguese (pt)" },
  { value: "zh",    label: "Chinese (zh)" },
];

// ── TTS Config Panel ──────────────────────────────────────────────────────────
function TTSConfigPanel({ settingMap, mutate, loaded }: SettingsProps) {
  const { authFetch } = useAuth();
  const { showToast } = useToast();

  const [provider, setProvider] = useState("cartesia");
  const [model,    setModel]    = useState("");
  const [voice,    setVoice]    = useState("");
  const [apiKey,   setApiKey]   = useState("");
  const [synced,   setSynced]   = useState(false);
  const [saving,   setSaving]   = useState(false);
  const [previewState, setPreviewState] = useState<"idle" | "loading" | "playing">("idle");

  if (loaded && !synced) {
    if (settingMap.tts_provider !== undefined) setProvider(settingMap.tts_provider || "cartesia");
    if (settingMap.tts_model    !== undefined) setModel(settingMap.tts_model || "");
    if (settingMap.tts_voice    !== undefined) setVoice(settingMap.tts_voice || "");
    if (settingMap.tts_api_key  !== undefined) setApiKey(settingMap.tts_api_key || "");
    setSynced(true);
  }

  async function handleSave() {
    setSaving(true);
    try {
      await Promise.all([
        ["tts_provider", provider],
        ["tts_model",    model],
        ["tts_voice",    voice],
        ["tts_api_key",  apiKey],
      ].map(([key, value]) =>
        authFetch(`/admin/settings/${key}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ value }),
        })
      ));
      mutate();
      showToast("TTS configuration saved", "success");
    } catch {
      showToast("Failed to save TTS configuration", "error");
    } finally {
      setSaving(false);
    }
  }

  async function handlePreview() {
    if (previewState !== "idle" || provider !== "openai") return;
    setPreviewState("loading");
    try {
      const params = new URLSearchParams({ voice: voice || "nova", model: model || "tts-1" });
      const resp = await authFetch(`/admin/tts/preview?${params}`);
      if (!resp || !resp.ok) throw new Error();
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      setPreviewState("playing");
      audio.play();
      audio.onended = () => { setPreviewState("idle"); URL.revokeObjectURL(url); };
      audio.onerror = () => { setPreviewState("idle"); URL.revokeObjectURL(url); };
    } catch {
      setPreviewState("idle");
    }
  }

  const models = TTS_MODELS[provider] || [];
  const previewIcon = previewState === "loading" ? "fa-spinner fa-spin"
    : previewState === "playing" ? "fa-volume-high" : "fa-play";

  return (
    <div className="card">
      <div className="settings-section-head" style={{ padding: "20px 20px 0" }}>
        <h2>TTS Configuration</h2>
        <p>Text-to-speech provider for the voice bot</p>
      </div>

      <div className="settings-form-grid">
        <div className="settings-form-field">
          <span className="settings-field-label">Provider</span>
          <select className="select" value={provider} onChange={(e) => { setProvider(e.target.value); setModel(""); setVoice(""); }} disabled={!loaded}>
            {TTS_PROVIDERS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Model</span>
          {models.length > 0 ? (
            <select className="select" value={model} onChange={(e) => setModel(e.target.value)} disabled={!loaded}>
              <option value="">— Default —</option>
              {models.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          ) : (
            <input className="input" type="text" value={model} onChange={(e) => setModel(e.target.value)} placeholder="Model ID" disabled={!loaded} />
          )}
          <span className="settings-field-helper">Provider-specific model identifier</span>
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Voice</span>
          {provider === "openai" ? (
            <div className="voice-preview-row">
              <select className="select" value={voice} onChange={(e) => setVoice(e.target.value)} disabled={!loaded} style={{ flex: 1 }}>
                <option value="">— Default (nova) —</option>
                {openaiVoiceList(model).map((v) => <option key={v.value} value={v.value}>{v.label}</option>)}
              </select>
              <button
                className={`voice-preview-btn${previewState === "playing" ? " playing" : ""}`}
                type="button"
                title="Preview voice"
                onClick={handlePreview}
                disabled={!loaded || previewState === "loading"}
              >
                <i className={`fa-solid ${previewIcon}`} />
                <span>{previewState === "loading" ? "Loading…" : previewState === "playing" ? "Playing" : "Preview"}</span>
              </button>
            </div>
          ) : (
            <input
              className="input"
              type="text"
              value={voice}
              onChange={(e) => setVoice(e.target.value)}
              placeholder={provider === "cartesia" ? "Voice UUID" : "Voice ID"}
              disabled={!loaded}
            />
          )}
          <span className="settings-field-helper">
            {provider === "openai"     ? "OpenAI voice name" :
             provider === "cartesia"   ? "Cartesia voice UUID from your dashboard" :
             provider === "elevenlabs" ? "ElevenLabs voice ID" : "Voice identifier"}
          </span>
        </div>

        <div className="settings-form-field" />

        <SecretField label="API Key" value={apiKey} onChange={setApiKey} disabled={!loaded}
          placeholder="Overrides environment variable if set" />

        <div className="settings-form-field full" style={{ marginTop: 4 }}>
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <button className="btn primary" onClick={handleSave} disabled={saving || !loaded} style={{ minWidth: 120 }}>
              {saving ? <><i className="fa-solid fa-spinner fa-spin" /> Saving…</> : <><i className="fa-solid fa-floppy-disk" /> Save Changes</>}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── STT Config Panel ──────────────────────────────────────────────────────────
function STTConfigPanel({ settingMap, mutate, loaded }: SettingsProps) {
  const { authFetch } = useAuth();
  const { showToast } = useToast();

  const [provider, setProvider] = useState("deepgram");
  const [model,    setModel]    = useState("");
  const [apiKey,   setApiKey]   = useState("");
  const [language, setLanguage] = useState("en");
  const [synced,   setSynced]   = useState(false);
  const [saving,   setSaving]   = useState(false);

  if (loaded && !synced) {
    if (settingMap.stt_provider !== undefined) setProvider(settingMap.stt_provider || "deepgram");
    if (settingMap.stt_model    !== undefined) setModel(settingMap.stt_model || "");
    if (settingMap.stt_api_key  !== undefined) setApiKey(settingMap.stt_api_key || "");
    if (settingMap.stt_language !== undefined) setLanguage(settingMap.stt_language || "en");
    setSynced(true);
  }

  async function handleSave() {
    setSaving(true);
    try {
      await Promise.all([
        ["stt_provider", provider],
        ["stt_model",    model],
        ["stt_api_key",  apiKey],
        ["stt_language", language],
      ].map(([key, value]) =>
        authFetch(`/admin/settings/${key}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ value }),
        })
      ));
      mutate();
      showToast("STT configuration saved", "success");
    } catch {
      showToast("Failed to save STT configuration", "error");
    } finally {
      setSaving(false);
    }
  }

  const models = STT_MODELS[provider] || [];

  return (
    <div className="card">
      <div className="settings-section-head" style={{ padding: "20px 20px 0" }}>
        <h2>STT Configuration</h2>
        <p>Speech-to-text provider for transcribing caller audio</p>
      </div>

      <div className="settings-form-grid">
        <div className="settings-form-field">
          <span className="settings-field-label">Provider</span>
          <select className="select" value={provider} onChange={(e) => { setProvider(e.target.value); setModel(""); }} disabled={!loaded}>
            {STT_PROVIDERS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Model</span>
          {models.length > 0 ? (
            <select className="select" value={model} onChange={(e) => setModel(e.target.value)} disabled={!loaded}>
              <option value="">— Default —</option>
              {models.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          ) : (
            <input className="input" type="text" value={model} onChange={(e) => setModel(e.target.value)} placeholder="Model ID" disabled={!loaded} />
          )}
          <span className="settings-field-helper">
            {provider === "deepgram" ? "Recommended: nova-3 for phone calls" : "whisper-1 is the standard model"}
          </span>
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Language</span>
          <select className="select" value={language} onChange={(e) => setLanguage(e.target.value)} disabled={!loaded || provider === "openai"}>
            {STT_LANGUAGES.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
          </select>
          {provider === "openai" && (
            <span className="settings-field-helper">Whisper auto-detects language</span>
          )}
        </div>

        <div className="settings-form-field" />

        <SecretField label="API Key" value={apiKey} onChange={setApiKey} disabled={!loaded}
          placeholder="Overrides environment variable if set" />

        <div className="settings-form-field full" style={{ marginTop: 4 }}>
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <button className="btn primary" onClick={handleSave} disabled={saving || !loaded} style={{ minWidth: 120 }}>
              {saving ? <><i className="fa-solid fa-spinner fa-spin" /> Saving…</> : <><i className="fa-solid fa-floppy-disk" /> Save Changes</>}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── General Panel ─────────────────────────────────────────────────────────────
function GeneralPanel({ settingMap, mutate, loaded }: SettingsProps) {
  const { authFetch } = useAuth();
  const { showToast } = useToast();

  const [appName,       setAppName]       = useState("LooperVoice Bot");
  const [logRetention,  setLogRetention]  = useState("30");
  const [fallbackPhone, setFallbackPhone] = useState("+1 (248) 555-0100");
  const [greeting,      setGreeting]      = useState("");
  const [synced,        setSynced]        = useState(false);
  const [saving,        setSaving]        = useState(false);

  if (loaded && !synced) {
    if (settingMap.ivr_greeting !== undefined) setGreeting(settingMap.ivr_greeting);
    setSynced(true);
  }

  async function handleSaveGreeting() {
    setSaving(true);
    try {
      const resp = await authFetch("/admin/settings/ivr_greeting", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ value: greeting }),
      });
      if (!resp || !resp.ok) throw new Error();
      mutate();
      showToast("IVR greeting saved", "success");
    } catch {
      showToast("Failed to save greeting", "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="card">
      <div className="settings-section-head" style={{ padding: "20px 20px 0" }}>
        <h2>General</h2>
        <p>Basic deployment metadata and global behaviors</p>
      </div>

      <div className="settings-form-grid">
        <div className="settings-form-field">
          <span className="settings-field-label">App Name</span>
          <input className="input" type="text" value={appName} onChange={(e) => setAppName(e.target.value)} />
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Deployment Environment</span>
          <div className="settings-env-display" style={{ paddingTop: 6 }}>
            <span className="badge amber" style={{ fontSize: 12, padding: "5px 10px" }}>
              <span className="bdot" style={{ marginRight: 6 }} />PRODUCTION
            </span>
          </div>
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Bot Version</span>
          <div className="settings-version-display">
            <span>v1.4.2</span>
            <span className="settings-version-sha">· sha 8f3a92e</span>
          </div>
        </div>

        <div className="settings-form-field">
          <span className="settings-field-label">Log Retention</span>
          <select className="select" value={logRetention} onChange={(e) => setLogRetention(e.target.value)}>
            <option value="7">7 days</option>
            <option value="14">14 days</option>
            <option value="30">30 days</option>
            <option value="60">60 days</option>
            <option value="90">90 days</option>
          </select>
        </div>

        <div className="settings-form-field full">
          <span className="settings-field-label">Default Fallback Phone</span>
          <input className="input" type="text" value={fallbackPhone} onChange={(e) => setFallbackPhone(e.target.value)} />
          <span className="settings-field-helper">Number to transfer to when the AI can&apos;t resolve a call</span>
        </div>

        <div className="settings-form-field full">
          <span className="settings-field-label">IVR Greeting</span>
          <div className="settings-greeting-wrap">
            <textarea
              className="input settings-greeting-textarea"
              rows={2}
              value={greeting}
              onChange={(e) => setGreeting(e.target.value)}
              disabled={!loaded}
              placeholder={!loaded ? "Loading…" : "Enter greeting message…"}
            />
            <div className="settings-greeting-footer">
              <span className="settings-field-helper" style={{ margin: 0 }}>
                <i className="fa-solid fa-circle-info" style={{ marginRight: 5, color: "var(--blue-2)", fontSize: 11 }} />
                Played by Twilio when a caller connects — before course selection
              </span>
              <button className="btn primary sm settings-save-btn" onClick={handleSaveGreeting} disabled={saving || !loaded}>
                {saving ? <><i className="fa-solid fa-spinner fa-spin" /> Saving…</> : <><i className="fa-solid fa-floppy-disk" /> Save</>}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Twilio Config Panel ───────────────────────────────────────────────────────
function TwilioPanel({ settingMap, mutate, loaded }: SettingsProps) {
  const { authFetch } = useAuth();
  const { showToast } = useToast();

  const [accountSid, setAccountSid] = useState("");
  const [authToken,  setAuthToken]  = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [synced,     setSynced]     = useState(false);
  const [saving,     setSaving]     = useState(false);

  if (loaded && !synced) {
    if (settingMap.twilio_account_sid      !== undefined) setAccountSid(settingMap.twilio_account_sid);
    if (settingMap.twilio_auth_token       !== undefined) setAuthToken(settingMap.twilio_auth_token);
    if (settingMap.twilio_webhook_base_url !== undefined) setWebhookUrl(settingMap.twilio_webhook_base_url);
    setSynced(true);
  }

  async function handleSave() {
    setSaving(true);
    try {
      await Promise.all([
        ["twilio_account_sid",      accountSid],
        ["twilio_auth_token",       authToken],
        ["twilio_webhook_base_url", webhookUrl],
      ].map(([key, value]) =>
        authFetch(`/admin/settings/${key}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ value }),
        })
      ));
      mutate();
      showToast("Twilio config saved", "success");
    } catch {
      showToast("Failed to save Twilio config", "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="card">
      <div className="settings-section-head" style={{ padding: "20px 20px 0" }}>
        <h2>Twilio Configuration</h2>
        <p>Voice provider credentials and webhook endpoints</p>
      </div>

      <div className="settings-form-grid">
        <SecretField label="Twilio Account SID" value={accountSid} onChange={setAccountSid} disabled={!loaded} />
        <SecretField label="Twilio Auth Token"  value={authToken}  onChange={setAuthToken}  disabled={!loaded} />

        <div className="settings-form-field full">
          <span className="settings-field-label">Webhook Base URL</span>
          <input
            className="input"
            type="text"
            value={webhookUrl}
            onChange={(e) => setWebhookUrl(e.target.value)}
            placeholder="https://your-server.example.com"
            disabled={!loaded}
          />
          <span className="settings-field-helper">
            Twilio voice events are POSTed to{" "}
            <code className="settings-inline-code">&lt;base&gt;/ivr/club-call</code>
          </span>
        </div>

        <div className="settings-form-field full" style={{ marginTop: 4 }}>
          <div style={{ display: "flex", justifyContent: "flex-end" }}>
            <button className="btn primary" onClick={handleSave} disabled={saving || !loaded} style={{ minWidth: 120 }}>
              {saving ? <><i className="fa-solid fa-spinner fa-spin" /> Saving…</> : <><i className="fa-solid fa-floppy-disk" /> Save Changes</>}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Placeholder Panel ─────────────────────────────────────────────────────────
function PlaceholderPanel({ label, icon }: { label: string; icon: string }) {
  return (
    <div className="card">
      <div className="settings-section-head" style={{ padding: "20px 20px 0" }}>
        <h2>{label}</h2>
        <p>Configuration options for {label.toLowerCase()}</p>
      </div>
      <div style={{ padding: "48px 20px", textAlign: "center" }}>
        <div style={{ marginBottom: 12 }}>
          <i className={`fa-solid ${icon}`} style={{ fontSize: 28, color: "var(--text-4)" }} />
        </div>
        <p style={{ color: "var(--text-3)", fontSize: 13, margin: 0 }}>{label} settings coming soon</p>
      </div>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState("general");

  // Single shared fetch — all panels read from this
  const { data: allSettings, mutate } = useSWR<Setting[]>("/admin/settings", authFetcher);
  const settingMap = Object.fromEntries((allSettings || []).map((s) => [s.key, s.value]));
  const loaded = !!allSettings;
  const sharedProps: SettingsProps = { settingMap, mutate, loaded };

  const activeTabDef = TABS.find((t) => t.id === activeTab)!;

  return (
    <>
      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">ADMIN</div>
          <h1>Settings</h1>
          <div className="page-header-subtitle">System-level configuration for the LooperVoice bot</div>
        </div>
      </div>

      <div className="page-body">
        <div className="settings-layout">
          <div className="settings-sidebar">
            {TABS.map((tab) => (
              <div
                key={tab.id}
                className={`settings-tab-item${activeTab === tab.id ? " active" : ""}`}
                onClick={() => setActiveTab(tab.id)}
              >
                <span className="settings-tab-num">{tab.num}</span>
                <span className="icon" style={{ width: 16, fontSize: 13, color: "var(--text-3)" }}>
                  <i className={`fa-solid ${tab.icon}`} />
                </span>
                <span className="settings-tab-label">{tab.label}</span>
              </div>
            ))}
          </div>

          <div className="settings-panel">
            {activeTab === "general" ? (
              <GeneralPanel {...sharedProps} />
            ) : activeTab === "twilio" ? (
              <TwilioPanel {...sharedProps} />
            ) : activeTab === "tts" ? (
              <TTSConfigPanel {...sharedProps} />
            ) : activeTab === "stt" ? (
              <STTConfigPanel {...sharedProps} />
            ) : (
              <PlaceholderPanel label={activeTabDef.label} icon={activeTabDef.icon} />
            )}
          </div>
        </div>
      </div>
    </>
  );
}
