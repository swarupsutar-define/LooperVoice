"use client";

import { useCallback, useRef, useState } from "react";

const ENV_PRESETS: Record<string, { dc_base_url: string; label: string }> = {
  Local:  { dc_base_url: "http://localhost:58947", label: "Local" },
  CC17:   { dc_base_url: "http://cc17.pos.clubcaddie.com", label: "CC17" },
  CC9:    { dc_base_url: "http://cc9.pos.clubcaddie.com",  label: "CC9" },
  CC5:    { dc_base_url: "http://cc5.pos.clubcaddie.com",  label: "CC5" },
  CC1:    { dc_base_url: "http://cc1.pos.clubcaddie.com",  label: "CC1" },
};

type Status = "idle" | "connecting" | "connected" | "ended" | "error";

interface Config {
  serverUrl: string;
  env: string;
  clubId: string;
  courseId: string;
  dcBaseUrl: string;
  courseName: string;
  clubName: string;
}

const DEFAULT_CONFIG: Config = {
  serverUrl: process.env.NEXT_PUBLIC_BOT_SERVER_URL ?? "http://localhost:8000",
  env: "Local",
  clubId: "",
  courseId: "",
  dcBaseUrl: ENV_PRESETS.Local.dc_base_url,
  courseName: "Test Course",
  clubName: "Define Golf Course",
};

export default function TestCallPage() {
  const [config, setConfig] = useState<Config>(DEFAULT_CONFIG);
  const [status, setStatus] = useState<Status>("idle");
  const [logs, setLogs] = useState<string[]>([]);
  const [duration, setDuration] = useState(0);
  const [speakerOn, setSpeakerOn] = useState(false);

  const pcRef = useRef<RTCPeerConnection | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<NodeJS.Timeout | null>(null);
  const pcIdRef = useRef<string | null>(null);
  const pendingIceRef = useRef<RTCIceCandidate[]>([]);

  function log(msg: string) {
    const ts = new Date().toLocaleTimeString("en-US", { hour12: false });
    setLogs(prev => [`[${ts}] ${msg}`, ...prev].slice(0, 60));
  }

  function setEnv(env: string) {
    const preset = ENV_PRESETS[env];
    setConfig(c => ({ ...c, env, dcBaseUrl: preset?.dc_base_url ?? c.dcBaseUrl }));
  }

  async function sendIceCandidates(candidates: RTCIceCandidate[]) {
    if (!pcIdRef.current || candidates.length === 0) return;
    try {
      await fetch(`${config.serverUrl}/webrtc/ice`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pc_id: pcIdRef.current,
          candidates: candidates.map(c => ({
            candidate:       c.candidate,
            sdp_mid:         c.sdpMid ?? "0",
            sdp_mline_index: c.sdpMLineIndex ?? 0,
          })),
        }),
      });
    } catch (e) {
      log(`ICE send error: ${e}`);
    }
  }

  const startCall = useCallback(async () => {
    if (status !== "idle" && status !== "ended" && status !== "error") return;
    setStatus("connecting");
    setLogs([]);
    setDuration(0);
    log("Requesting microphone…");

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      streamRef.current = stream;
      log("Microphone granted.");

      const pc = new RTCPeerConnection({
        iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
      });
      pcRef.current = pc;
      pendingIceRef.current = [];

      stream.getAudioTracks().forEach(track => pc.addTrack(track, stream));

      pc.ontrack = (e) => {
        log("Bot audio track received.");
        if (!audioRef.current) return;
        audioRef.current.srcObject = e.streams[0];
        audioRef.current.play().catch(() => {});
      };

      pc.onicecandidate = async (e) => {
        if (!e.candidate) return;
        if (pcIdRef.current) {
          await sendIceCandidates([e.candidate]);
        } else {
          pendingIceRef.current.push(e.candidate);
        }
      };

      pc.onconnectionstatechange = () => {
        log(`Connection state: ${pc.connectionState}`);
        if (pc.connectionState === "connected") {
          setStatus("connected");
          timerRef.current = setInterval(() => setDuration(d => d + 1), 1000);
        }
        if (pc.connectionState === "disconnected" || pc.connectionState === "failed" || pc.connectionState === "closed") {
          cleanup();
          setStatus("ended");
        }
      };

      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      log("Sending SDP offer to server…");

      const resp = await fetch(`${config.serverUrl}/webrtc/offer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sdp: offer.sdp,
          type: offer.type,
          request_data: {
            env:        config.env,
            club_id:    parseInt(config.clubId)  || 0,
            course_id:  parseInt(config.courseId) || 0,
            dc_base_url: config.dcBaseUrl,
            course_name: config.courseName,
            club_name:  config.clubName,
          },
        }),
      });

      if (!resp.ok) {
        const err = await resp.text();
        throw new Error(`Server error ${resp.status}: ${err}`);
      }

      const answer = await resp.json();
      pcIdRef.current = answer.pc_id;
      log(`Got SDP answer (pc_id=${answer.pc_id}).`);

      await pc.setRemoteDescription({ sdp: answer.sdp, type: answer.type });

      if (pendingIceRef.current.length > 0) {
        log(`Sending ${pendingIceRef.current.length} buffered ICE candidates…`);
        await sendIceCandidates(pendingIceRef.current);
        pendingIceRef.current = [];
      }

      log("WebRTC handshake complete — waiting for bot…");
    } catch (e: unknown) {
      log(`Error: ${e instanceof Error ? e.message : String(e)}`);
      setStatus("error");
      cleanup();
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [config, status]);

  function cleanup() {
    if (timerRef.current) { clearInterval(timerRef.current); timerRef.current = null; }
    if (pcRef.current) { pcRef.current.close(); pcRef.current = null; }
    if (streamRef.current) { streamRef.current.getTracks().forEach(t => t.stop()); streamRef.current = null; }
    if (audioRef.current) { audioRef.current.srcObject = null; }
    pcIdRef.current = null;
    pendingIceRef.current = [];
    setSpeakerOn(false);
  }

  async function toggleSpeaker() {
    const audio = audioRef.current;
    if (!audio) return;
    const next = !speakerOn;

    // ── Desktop: setSinkId supported (Chrome/Edge/Firefox desktop) ────────────
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    if (typeof (audio as any).setSinkId === "function") {
      if (!next) {
        try {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          await (audio as any).setSinkId("");
          setSpeakerOn(false);
          log("Speaker: off — reset to default output");
        } catch (e) {
          log(`Speaker error: ${(e as Error).message}`);
        }
        return;
      }

      // Step 1 — selectAudioOutput() shows Chrome's native device picker (Chrome 116+).
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      if (typeof (navigator.mediaDevices as any).selectAudioOutput === "function") {
        try {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          const device = await (navigator.mediaDevices as any).selectAudioOutput() as MediaDeviceInfo;
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          await (audio as any).setSinkId(device.deviceId);
          setSpeakerOn(true);
          log(`Speaker: ${device.label || device.deviceId}`);
          return;
        } catch (e) {
          const err = e as DOMException;
          if (err.name === "AbortError") { log("Speaker: selection cancelled"); return; }
          log(`selectAudioOutput failed (${err.name}) — trying enumeration…`);
        }
      }

      // Step 2 — Enumerate output devices. After mic permission is granted (call active),
      // Chrome returns real deviceIds for audiooutput entries.
      try {
        const devices = await navigator.mediaDevices.enumerateDevices();
        const outputs = devices.filter(d => d.kind === "audiooutput" && d.deviceId !== "");
        const speaker =
          outputs.find(d => /speaker|built.?in|internal/i.test(d.label)) ||
          outputs.find(d => d.deviceId === "default")                      ||
          outputs[0];
        if (speaker) {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          await (audio as any).setSinkId(speaker.deviceId);
          setSpeakerOn(true);
          log(`Speaker: ${speaker.label || speaker.deviceId}`);
          return;
        }
        log(`Enumeration found ${outputs.length} output(s) — no usable device, using system default`);
      } catch (e) {
        log(`Enumeration error: ${(e as Error).message}`);
      }

      // Step 3 — Last resort: setSinkId("") = OS-chosen default output device
      try {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        await (audio as any).setSinkId("");
        setSpeakerOn(true);
        log("Speaker: using system default output device");
      } catch (e) {
        log(`Speaker error: ${(e as Error).message}`);
      }
      return;
    }

    // ── Mobile: setSinkId not implemented (Android Chrome / iOS Safari) ────────
    // Android Chrome routes WebRTC audio through the earpiece by default (OS voice-call
    // behaviour). To hear on loudspeaker, use the phone's own speaker button or the
    // Android notification-panel speaker toggle during the call.
    log("Speaker: your browser does not support audio output switching. On Android, use the speaker button in the call notification or your phone's earpiece/speaker toggle.");
  }

  function endCall() {
    cleanup();
    setStatus("ended");
    log("Call ended by user.");
  }

  const isActive = status === "connecting" || status === "connected";

  function formatDuration(s: number) {
    const m = Math.floor(s / 60).toString().padStart(2, "0");
    const sec = (s % 60).toString().padStart(2, "0");
    return `${m}:${sec}`;
  }

  const statusMeta: Record<Status, { label: string; color: string }> = {
    idle:       { label: "Ready",      color: "var(--text-3)" },
    connecting: { label: "Connecting", color: "var(--amber)" },
    connected:  { label: "In Call",    color: "var(--green)" },
    ended:      { label: "Call Ended", color: "var(--text-3)" },
    error:      { label: "Error",      color: "var(--red)" },
  };

  return (
    <div>
      {/* hidden audio element for bot output */}
      <audio ref={audioRef} autoPlay playsInline style={{ display: "none" }} />

      <div className="page-header">
        <div className="page-header-left">
          <div className="crumbs">Tools</div>
          <h1>Test Call</h1>
          <div className="subtitle">Make a live WebRTC call to the bot from your browser</div>
        </div>
      </div>

      <div className="page-body">
        <div className="test-call-layout">

          {/* ── Config panel ── */}
          <div className="card">
            <div className="card-header">
              <h3><i className="fa-solid fa-sliders" style={{ color: "var(--blue)" }} /> Configuration</h3>
            </div>
            <div className="card-pad" style={{ display: "flex", flexDirection: "column", gap: 14 }}>

              <div className="field-row" style={{ marginBottom: 0 }}>
                <label>Server URL</label>
                <input
                  className="input mono"
                  value={config.serverUrl}
                  onChange={e => setConfig(c => ({ ...c, serverUrl: e.target.value }))}
                  disabled={isActive}
                  placeholder="http://localhost:8000"
                />
              </div>

              <div className="field-row" style={{ marginBottom: 0 }}>
                <label>Environment</label>
                <select
                  className="select"
                  value={config.env}
                  onChange={e => setEnv(e.target.value)}
                  disabled={isActive}
                  style={{ width: "100%" }}
                >
                  {Object.keys(ENV_PRESETS).map(env => (
                    <option key={env} value={env}>{env}</option>
                  ))}
                </select>
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div className="field-row" style={{ marginBottom: 0 }}>
                  <label>Club ID</label>
                  <input
                    className="input mono"
                    type="number"
                    value={config.clubId}
                    onChange={e => setConfig(c => ({ ...c, clubId: e.target.value }))}
                    disabled={isActive}
                    placeholder="e.g. 1234"
                  />
                </div>
                <div className="field-row" style={{ marginBottom: 0 }}>
                  <label>Course ID</label>
                  <input
                    className="input mono"
                    type="number"
                    value={config.courseId}
                    onChange={e => setConfig(c => ({ ...c, courseId: e.target.value }))}
                    disabled={isActive}
                    placeholder="e.g. 103274"
                  />
                </div>
              </div>

              <div className="field-row" style={{ marginBottom: 0 }}>
                <label>GolferWebAPI URL</label>
                <input
                  className="input mono"
                  value={config.dcBaseUrl}
                  onChange={e => setConfig(c => ({ ...c, dcBaseUrl: e.target.value }))}
                  disabled={isActive}
                  placeholder="http://localhost:58947"
                />
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                <div className="field-row" style={{ marginBottom: 0 }}>
                  <label>Course Name</label>
                  <input
                    className="input"
                    value={config.courseName}
                    onChange={e => setConfig(c => ({ ...c, courseName: e.target.value }))}
                    disabled={isActive}
                  />
                </div>
                <div className="field-row" style={{ marginBottom: 0 }}>
                  <label>Club Name</label>
                  <input
                    className="input"
                    value={config.clubName}
                    onChange={e => setConfig(c => ({ ...c, clubName: e.target.value }))}
                    disabled={isActive}
                  />
                </div>
              </div>

            </div>
          </div>

          {/* ── Call panel ── */}
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>

            {/* Call control card */}
            <div className="card">
              <div className="card-pad" style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 20, padding: "32px 20px" }}>

                {/* Status indicator */}
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  {(status === "connecting" || status === "connected") && (
                    <span className={`live-dot${status === "connecting" ? " amber" : ""}`} />
                  )}
                  <span style={{
                    fontFamily: "var(--font-mono)",
                    fontSize: 12,
                    textTransform: "uppercase",
                    letterSpacing: "0.12em",
                    color: statusMeta[status].color,
                  }}>
                    {statusMeta[status].label}
                  </span>
                  {status === "connected" && (
                    <span style={{ fontFamily: "var(--font-mono)", fontSize: 12, color: "var(--text-2)", marginLeft: 8 }}>
                      {formatDuration(duration)}
                    </span>
                  )}
                </div>

                {/* Big call button */}
                <button
                  onClick={isActive ? endCall : startCall}
                  style={{
                    width: 80, height: 80,
                    borderRadius: "50%",
                    border: "none",
                    cursor: "pointer",
                    display: "grid", placeItems: "center",
                    fontSize: 28,
                    background: isActive
                      ? "rgba(239,68,68,0.15)"
                      : "rgba(34,197,94,0.15)",
                    color: isActive ? "var(--red)" : "var(--green)",
                    boxShadow: isActive
                      ? "0 0 0 1px rgba(239,68,68,0.3), 0 8px 24px -8px rgba(239,68,68,0.4)"
                      : "0 0 0 1px rgba(34,197,94,0.3), 0 8px 24px -8px rgba(34,197,94,0.4)",
                    transition: "all 0.2s",
                  }}
                  title={isActive ? "End call" : "Start call"}
                >
                  <i className={`fa-solid ${isActive ? "fa-phone-slash" : "fa-phone"}`} />
                </button>

                <span style={{ fontSize: 12, color: "var(--text-3)" }}>
                  {isActive ? "Click to end the call" : "Click to start a test call"}
                </span>

                {/* Speaker toggle */}
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
                  <button
                    onClick={toggleSpeaker}
                    style={{
                      width: 44, height: 44,
                      borderRadius: "50%",
                      cursor: "pointer",
                      display: "grid", placeItems: "center",
                      fontSize: 17,
                      background: speakerOn
                        ? "rgba(6,182,212,0.15)"
                        : "rgba(107,122,153,0.08)",
                      color: speakerOn ? "var(--cyan)" : "var(--text-3)",
                      boxShadow: speakerOn
                        ? "0 0 0 1px rgba(6,182,212,0.35), 0 4px 14px -6px rgba(6,182,212,0.4)"
                        : "0 0 0 1px rgba(107,122,153,0.18)",
                      transition: "all 0.2s",
                    }}
                    title={speakerOn ? "Disable speakerphone" : "Enable speakerphone"}
                  >
                    <i className={`fa-solid ${speakerOn ? "fa-volume-high" : "fa-volume-low"}`} />
                  </button>
                  <span style={{
                    fontSize: 10,
                    fontFamily: "var(--font-mono)",
                    textTransform: "uppercase",
                    letterSpacing: "0.1em",
                    color: speakerOn ? "var(--cyan)" : "var(--text-3)",
                  }}>
                    {speakerOn ? "Speaker On" : "Speaker"}
                  </span>
                </div>

              </div>
            </div>

            {/* Activity log */}
            <div className="card">
              <div className="card-header">
                <h3><i className="fa-solid fa-terminal" style={{ color: "var(--cyan)" }} /> Activity Log</h3>
                {logs.length > 0 && (
                  <button
                    className="btn ghost sm"
                    onClick={() => setLogs([])}
                    style={{ fontSize: 11 }}
                  >
                    Clear
                  </button>
                )}
              </div>
              <div style={{
                fontFamily: "var(--font-mono)",
                fontSize: 11.5,
                padding: "12px 16px",
                minHeight: 160,
                maxHeight: 320,
                overflowY: "auto",
                display: "flex",
                flexDirection: "column",
                gap: 4,
              }}>
                {logs.length === 0 ? (
                  <span style={{ color: "var(--text-4)" }}>No activity yet. Click Call to begin.</span>
                ) : (
                  logs.map((line, i) => (
                    <div key={i} style={{ color: line.includes("Error") ? "var(--red)" : "var(--text-2)" }}>
                      {line}
                    </div>
                  ))
                )}
              </div>
            </div>

          </div>
        </div>
      </div>
    </div>
  );
}
