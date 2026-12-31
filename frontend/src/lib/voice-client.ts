/**
 * Real-time Voice AI WebSocket Client with Audio Lip Sync & Mute Controls.
 * Connects to /api/v1/ws/voice/{sessionId}, executes the mandatory auth handshake,
 * captures 24kHz PCM audio from microphone, and streams playback audio from Nova 2.5 Sonic.
 *
 * NOTE: As per Phase 0 architecture and Customer Portal requirements, transcripts and chat
 * text are NOT presented to the customer. All interaction occurs through voice and audio cues.
 */

import { AudioLipSyncEngine, type LipSyncFrame } from "./audio-lip-sync";

export type VoiceState = "idle" | "connecting" | "offline_preview" | "listening" | "thinking" | "speaking" | "interrupted" | "completed" | "error";
export type AudioQualityState = "voice_clear" | "background_noise" | "multiple_voices" | "speak_clearly";

export interface AudioQualityInfo {
  state: AudioQualityState;
  noiseFloorRms: number;
  speechRms: number;
  snrDb: number;
  pushToTalkEnabled: boolean;
  pushToTalkActive: boolean;
}

export interface MicrophoneCapabilitiesInfo {
  echoCancellation: boolean;
  noiseSuppression: boolean;
  autoGainControl: boolean;
  voiceIsolation: boolean;
  sampleRate: number | null;
  channelCount: number | null;
}

export interface VoiceClientOptions {
  sessionId: string;
  accessToken: string;
  wsUrl?: string;
  onStateChange?: (state: VoiceState) => void;
  onError?: (error: string) => void;
  onSiteVisitBooked?: (bookingData: any) => void;
  onBookingVerification?: (message: any) => void;
  onLanguageChange?: (language: string, voiceId?: string) => void;
  onPropertySelected?: (projectId: string, projectName?: string) => void;
  onPropertyLocation?: (locationData: any) => void;
  onToolStart?: (toolName: string) => void;
  onToolComplete?: (toolName: string, success: boolean, data: any, turnId?: string, turnEpoch?: number) => void;
  onSessionWarning?: (message: string, remainingSeconds: number) => void;
  onSessionNotice?: (notice: string | null) => void;
  onSessionCompleted?: (message: string) => void;
  onTranscript?: (role: "user" | "assistant", delta: string, isFinal: boolean, turnId?: string) => void;
  onSessionStarted?: (customerName?: string, sessionId?: string) => void;
  onDriverModeChange?: (mode: "mock" | "nova_sonic") => void;
  onAudioQualityChange?: (info: AudioQualityInfo) => void;
  onVoiceQualityWarning?: (warning: { state: AudioQualityState; message: string }) => void;
  language?: string;
  allowLanguageSwitch?: boolean;
  voiceId?: string;
  echoGracePeriodMs?: number;
  bargeInRmsThreshold?: number;
  bargeInConsecutiveFrames?: number;
}

export class VoiceClient {
  private ws: WebSocket | null = null;
  private audioContext: AudioContext | null = null;
  private analyserNode: AnalyserNode | null = null;
  private lipSyncEngine: AudioLipSyncEngine = new AudioLipSyncEngine();
  private mediaStream: MediaStream | null = null;
  private processor: ScriptProcessorNode | null = null;
  private isConnected = false;
  private isMuted = false;
  private state: VoiceState = "idle";
  private language: string = "en-US";
  private allowLanguageSwitch = false;
  private pendingLanguageRequest: string | null = null;
  private languageRequestSequence = 0;
  private languagePlaybackGeneration = 0;
  private languageSwitchTimer: ReturnType<typeof setTimeout> | null = null;
  private voiceId?: string;

  private audioQueue: AudioBuffer[] = [];
  private activeSources: AudioBufferSourceNode[] = [];
  private scheduledEndTime = 0;
  private playbackEndTimer: any = null;
  private initTimeoutTimer: any = null;
  private muteGainNode: GainNode | null = null;
  private isPlaying = false;
  private vocalBargeInFrames = 0;
  private playbackStartTime = 0;
  private responseAudioTimer: ReturnType<typeof setTimeout> | null = null;
  private assistantAudioSeen = false;
  private audioPlaybackConfirmed = false;
  private audioResumeHooked = false;
  private isRecoveringStream = false;
  private spokenMockTurns = new Set<string>();
  private conversationStartPerf = 0;
  private firstMicPerf = 0;
  private firstAudioPerf = 0;
  private keepaliveTimer: ReturnType<typeof setInterval> | null = null;
  private lastAudioCaptureAt: number | null = null;
  private lastAudioFrameSentAt: number | null = null;
  private lastInteractiveEventAt: number | null = null;
  private audioFramesSentCount = 0;
  private silenceFramesSentCount = 0;
  private lastErrorCode: string | null = null;
  private lifecyclePhase: "idle" | "connecting" | "streaming" | "completed" | "error" = "idle";
  private echoGracePeriodMs = 800;
  private bargeInRmsThreshold = 0.15;
  private bargeInConsecutiveFrames = 3;
  private audioChunksReceived = 0;
  private audioBytesReceived = 0;
  private audioBuffersScheduled = 0;
  private audioBuffersCompleted = 0;
  private audioBuffersCancelled = 0;
  private scheduledPlaybackDurationSec = 0;
  private firstAudioReceiptPerfMs: number | null = null;
  private firstPlaybackStartPerfMs: number | null = null;
  private audioDecodeFailures = 0;
  private localBargeInTriggers = 0;
  private providerInterruptTriggers = 0;
  private lastStopPlaybackReason: string | null = null;
  private lastWsCloseCode: number | null = null;
  private lastWsCloseReason: string | null = null;

  private sessionId: string;
  private accessToken: string;
  private wsUrl: string;
  private onStateChange?: (state: VoiceState) => void;
  private onError?: (error: string) => void;
  private onSiteVisitBooked?: (bookingData: any) => void;
  private onBookingVerification?: (message: any) => void;
  private onLanguageChange?: (language: string, voiceId?: string) => void;
  private onPropertySelected?: (projectId: string, projectName?: string) => void;
  private onPropertyLocation?: (locationData: any) => void;
  private onToolStart?: (toolName: string) => void;
  private onToolComplete?: (toolName: string, success: boolean, data: any, turnId?: string, turnEpoch?: number) => void;
  private onSessionWarning?: (message: string, remainingSeconds: number) => void;
  private onSessionNotice?: (notice: string | null) => void;
  private latestUiToolEpoch: number = 0;
  private latestCompanyUserTurnId: string | null = null;
  private cancelledTurnIds: Set<string> = new Set();
  private onSessionCompleted?: (message: string) => void;
  private onTranscript?: (role: "user" | "assistant", delta: string, isFinal: boolean, turnId?: string) => void;
  private onSessionStarted?: (customerName?: string, sessionId?: string) => void;
  private onDriverModeChange?: (mode: "mock" | "nova_sonic") => void;
  private driverMode: "mock" | "nova_sonic" = "nova_sonic";
  private previewUtterance: SpeechSynthesisUtterance | null = null;
  private assistantTextSeenInTurn: boolean = false;
  private wasEverConnected: boolean = false;
  private manualStop: boolean = false;
  private reconnectAttempts: number = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private sessionCompleted: boolean = false;
  private startEpoch = 0;
  private microphoneRequestPending = false;
  private readRecoverySupported = false;
  private resumeReadContext = false;
  private bookingVerificationPending = false;
  private onAudioQualityChange?: (info: AudioQualityInfo) => void;
  private onVoiceQualityWarning?: (warning: { state: AudioQualityState; message: string }) => void;
  private highpassFilterNode: BiquadFilterNode | null = null;
  private pushToTalkEnabled = false;
  private pushToTalkActive = false;
  private noiseFloorRms = 0.008;
  private speechHangoverFrames = 0;
  private noisyFloorFrames = 0;
  private lastAudioQualityState: AudioQualityState = "voice_clear";
  private lastAudioQualitySentAt = 0;
  private microphoneCapabilities: MicrophoneCapabilitiesInfo = {
    echoCancellation: false,
    noiseSuppression: false,
    autoGainControl: false,
    voiceIsolation: false,
    sampleRate: null,
    channelCount: null,
  };

  constructor(options: VoiceClientOptions) {
    this.sessionId = options.sessionId;
    this.accessToken = options.accessToken;
    const rawWsUrl = (options.wsUrl || process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8001/api/v1/ws/voice").replace(/\/+$/, "");
    this.wsUrl = rawWsUrl.endsWith("/api/v1/ws/voice") ? rawWsUrl : `${rawWsUrl}/api/v1/ws/voice`;
    this.onStateChange = options.onStateChange;
    this.onError = options.onError;
    this.onSiteVisitBooked = options.onSiteVisitBooked;
    this.onBookingVerification = options.onBookingVerification;
    this.onLanguageChange = options.onLanguageChange;
    this.onPropertySelected = options.onPropertySelected;
    this.onPropertyLocation = options.onPropertyLocation;
    this.onToolStart = options.onToolStart;
    this.onToolComplete = options.onToolComplete;
    this.onSessionWarning = options.onSessionWarning;
    this.onSessionNotice = options.onSessionNotice;
    this.onSessionCompleted = options.onSessionCompleted;
    this.onTranscript = options.onTranscript;
    this.onSessionStarted = options.onSessionStarted;
    this.onDriverModeChange = options.onDriverModeChange;
    this.onAudioQualityChange = options.onAudioQualityChange;
    this.onVoiceQualityWarning = options.onVoiceQualityWarning;
    this.allowLanguageSwitch = options.allowLanguageSwitch === true;
    if (options.language) this.language = options.language;
    if (options.voiceId) this.voiceId = options.voiceId;
    if (typeof options.echoGracePeriodMs === "number") this.echoGracePeriodMs = options.echoGracePeriodMs;
    if (typeof options.bargeInRmsThreshold === "number") this.bargeInRmsThreshold = options.bargeInRmsThreshold;
    if (typeof options.bargeInConsecutiveFrames === "number") this.bargeInConsecutiveFrames = options.bargeInConsecutiveFrames;
  }

  private setState(state: VoiceState) {
    this.state = state;
    if (["connecting", "completed", "error", "idle"].includes(state)) { this.latestCompanyUserTurnId = null; this.clearCompanyGallery(); }
    this.onStateChange?.(state);
  }

  private clearCompanyGallery(): void {
    if (typeof window !== "undefined") window.dispatchEvent(new Event("brainmagic-company-gallery-clear"));
  }

  private setReadyState(): void {
    if (!this.isConnected) return;
    this.setState(this.driverMode === "mock" ? "offline_preview" : this.mediaStream ? "listening" : "connecting");
  }

  public getState(): VoiceState {
    return this.state;
  }

  public getIsMuted(): boolean {
    return this.isMuted;
  }

  public getDiagnostics() {
    return {
      lastAudioCaptureAt: this.lastAudioCaptureAt,
      lastAudioFrameSentAt: this.lastAudioFrameSentAt,
      lastInteractiveEventAt: this.lastInteractiveEventAt,
      isMuted: this.isMuted,
      wsState: this.ws ? this.ws.readyState : null,
      audioFramesSentCount: this.audioFramesSentCount,
      silenceFramesSentCount: this.silenceFramesSentCount,
      lastErrorCode: this.lastErrorCode,
      lifecyclePhase: this.lifecyclePhase,
    };
  }

  private sendKeepaliveSilenceFrame(): void {
    if (this.pendingLanguageRequest) return;
    if (!this.isConnected || this.driverMode !== "nova_sonic") return;
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    const now = Date.now();
    if (this.lastAudioFrameSentAt !== null && now - this.lastAudioFrameSentAt < 10000) return;
    const zeroPcm = new Int16Array(3840); // 160ms of 24kHz PCM silence
    this.ws.send(zeroPcm.buffer);
    this.lastAudioFrameSentAt = now;
    this.silenceFramesSentCount++;
  }

  public mute(): void {
    this.isMuted = true;
    if (this.mediaStream) {
      this.mediaStream.getAudioTracks().forEach((t) => {
        t.enabled = false;
      });
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore speech synthesis cancellation errors
      }
    }
  }

  public unmute(): void {
    this.isMuted = false;
    if (this.mediaStream) {
      this.mediaStream.getAudioTracks().forEach((t) => {
        t.enabled = true;
      });
    }
  }

  public toggleMute(): boolean {
    if (this.isMuted) {
      this.unmute();
    } else {
      this.mute();
    }
    return this.isMuted;
  }

  public setPushToTalkMode(enabled: boolean): void {
    this.pushToTalkEnabled = Boolean(enabled);
    if (!this.pushToTalkEnabled) {
      this.pushToTalkActive = false;
    }
    this.emitAudioQuality(this.lastAudioQualityState, 0);
  }

  public getPushToTalkMode(): boolean {
    return this.pushToTalkEnabled;
  }

  public setPushToTalkActive(active: boolean): void {
    this.pushToTalkActive = Boolean(active);
    this.emitAudioQuality(this.lastAudioQualityState, 0);
  }

  public getPushToTalkActive(): boolean {
    return this.pushToTalkActive;
  }

  public getMicrophoneCapabilities(): MicrophoneCapabilitiesInfo {
    return { ...this.microphoneCapabilities };
  }

  public getAudioQualityInfo(): AudioQualityInfo {
    return {
      state: this.lastAudioQualityState,
      noiseFloorRms: Number(this.noiseFloorRms.toFixed(4)),
      speechRms: 0,
      snrDb: 0,
      pushToTalkEnabled: this.pushToTalkEnabled,
      pushToTalkActive: this.pushToTalkActive,
    };
  }

  private emitAudioQuality(state: AudioQualityState, speechRms: number, snrDb: number = 20): void {
    this.lastAudioQualityState = state;
    this.onAudioQualityChange?.({
      state,
      noiseFloorRms: Number(this.noiseFloorRms.toFixed(4)),
      speechRms: Number(speechRms.toFixed(4)),
      snrDb: Number(snrDb.toFixed(1)),
      pushToTalkEnabled: this.pushToTalkEnabled,
      pushToTalkActive: this.pushToTalkActive,
    });
  }

  private sendAudioQualityTelemetry(state: AudioQualityState, speechRms: number, snrDb: number): void {
    const now = Date.now();
    const stateChanged = state !== this.lastAudioQualityState;
    if (!stateChanged && now - this.lastAudioQualitySentAt < 3000) return;
    this.lastAudioQualitySentAt = now;
    this.emitAudioQuality(state, speechRms, snrDb);
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      try {
        this.ws.send(
          JSON.stringify({
            type: "audio_quality",
            state,
            noise_floor_rms: Number(this.noiseFloorRms.toFixed(4)),
            speech_rms: Number(speechRms.toFixed(4)),
            snr_db: Number(snrDb.toFixed(1)),
            echo_cancellation: this.microphoneCapabilities.echoCancellation,
            noise_suppression: this.microphoneCapabilities.noiseSuppression,
            auto_gain_control: this.microphoneCapabilities.autoGainControl,
          })
        );
      } catch {
        // Non-fatal telemetry send failure
      }
    }
  }

  public getLipSyncFrame(): LipSyncFrame {
    return this.lipSyncEngine.update();
  }

  private clearLanguageRequest(): void {
    if (this.languageSwitchTimer) clearTimeout(this.languageSwitchTimer);
    this.languageSwitchTimer = null;
    this.pendingLanguageRequest = null;
  }

  private acceptLanguageAcknowledgement(msg: any): boolean {
    if (this.pendingLanguageRequest) {
      if (msg.request_id !== this.pendingLanguageRequest) {
        this.stop();
        this.onSessionNotice?.("Unexpected language acknowledgement. Please reconnect.");
        return false;
      }

      this.clearLanguageRequest();
      return true;
    }

    return msg.request_id == null;
  }

  public setLanguage(language: string, voiceId?: string): void {
    if (!this.isConnected || !this.ws || this.ws.readyState !== WebSocket.OPEN) {
      this.onSessionNotice?.("Wait until the voice connection is ready.");
      return;
    }

    if (
        this.pendingLanguageRequest ||
        this.bookingVerificationPending ||
        !["listening", "offline_preview"].includes(this.state) ||
        this.isPlaying
    ) {
      this.onSessionNotice?.("Wait for the current response or verification to finish before switching language.");
      return;
    }

    const requestId = "lang-" + this.startEpoch + "-" + (++this.languageRequestSequence);

    this.pendingLanguageRequest = requestId;
    this.onSessionNotice?.("Changing conversation language. Please wait.");

    this.languageSwitchTimer = setTimeout(() => {
      if (this.pendingLanguageRequest !== requestId) return;

      this.stop();
      this.onSessionNotice?.("Language change timed out. Please reconnect.");
    }, 90000);

    try {
      this.ws.send(JSON.stringify({
        type: "set_language",
        language,
        voice_id: voiceId,
        request_id: requestId,
      }));

    } catch {
      this.stop();
      this.onSessionNotice?.("Language request could not be sent. Please reconnect.");
    }
  }

  public selectProperty(projectId: string): void {
    if (this.pendingLanguageRequest) return;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(
        JSON.stringify({
          type: "select_property",
          project_id: projectId,
        })
      );
    }
  }

  public sendBookingVerification(challengeId: string, code: string): boolean {
    if (this.pendingLanguageRequest) return false;
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN || !/^\d{6}$/.test(code)) return false;
    this.ws.send(JSON.stringify({ type: "booking_otp", challenge_id: challengeId, code }));
    return true;
  }

  public cancelBookingVerification(challengeId: string): boolean {
    if (this.pendingLanguageRequest) return false;
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify({ type: "booking_otp_cancel", challenge_id: challengeId }));
    return true;
  }

  public sendTextMessage(text: string): void {
    if (this.pendingLanguageRequest) return;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(
        JSON.stringify({
          type: "text",
          content: text,
        })
      );
    }
  }

  public async start(): Promise<void> {
    if (
      this.isConnected ||
      this.state === "connecting" ||
      (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING))
    ) {
      return;
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    const startEpoch = ++this.startEpoch;
    this.microphoneRequestPending = false;
    this.manualStop = false;
    this.sessionCompleted = false;
    this.assistantTextSeenInTurn = false;
    this.assistantAudioSeen = false;
    this.audioPlaybackConfirmed = false;
    this.isRecoveringStream = false;
    this.conversationStartPerf = typeof performance !== "undefined" ? performance.now() : Date.now();
    this.setState("connecting");

    try {
      // Unlock playback during the deliberate Start click. Offline preview does not
      // request microphone permission; Nova sessions request it after driver detection.
      if (typeof window !== "undefined") {
        const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
        if (AudioCtx && !this.audioContext) this.audioContext = new AudioCtx({ sampleRate: 24000 });
        if (this.audioContext?.state === "suspended") await this.audioContext.resume();
        if (startEpoch !== this.startEpoch || this.manualStop) return;
        if ("speechSynthesis" in window) {
          window.speechSynthesis.cancel();
          const unlockSpeech = new SpeechSynthesisUtterance(" ");
          unlockSpeech.volume = 0;
          window.speechSynthesis.speak(unlockSpeech);
        }
      }
    } catch (err: any) {
      if (startEpoch !== this.startEpoch || this.manualStop) return;
      this.teardownAudio();
      this.setState("error");
      this.onError?.(`Audio output could not be initialized: ${err?.message || "browser audio is unavailable"}`);
      return;
    }

    if (startEpoch !== this.startEpoch || this.manualStop) return;
    if (this.initTimeoutTimer) clearTimeout(this.initTimeoutTimer);
    this.initTimeoutTimer = setTimeout(() => {
      if (!this.isConnected) {
        this.setState("error");
        this.teardownAudio();
        if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
          try { this.ws.close(1000, "Initialization timed out"); } catch { /* ignore */ }
        }
        this.onError?.("Voice session initialization timed out. The voice service did not respond.");
      }
    }, 10000);

    const targetUrl = `${this.wsUrl}/${this.sessionId}`;
    console.info(`[VoiceStartDiag] voice_client_start_called websocket_open_attempted url=${targetUrl}`);
    let socket: WebSocket;
    try {
      socket = new WebSocket(targetUrl);
    } catch {
      this.teardownAudio();
      this.setState("error");
      this.onError?.("Voice connection could not be opened. Check your network and start a new conversation.");
      return;
    }
    this.ws = socket;
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      if (this.ws !== socket) return;
      console.info(`[VoiceStartDiag] websocket_connected url=${targetUrl}`);
      socket.send(JSON.stringify({
        type: "auth", token: this.accessToken, language: this.language, voice_id: this.voiceId,
        ...(this.allowLanguageSwitch ? { allow_language_switch: true } : {}),
        ...(this.resumeReadContext ? { resume_read_context: true } : {}),
      }));
    };
    socket.onmessage = async (event) => {
      if (this.ws !== socket) return;
      if (event.data instanceof ArrayBuffer) {
        this.playAudioChunk(event.data);
        return;
      }
      if (typeof Blob !== "undefined" && event.data instanceof Blob) {
        const generation = this.languagePlaybackGeneration;
        const buf = await event.data.arrayBuffer();

        if (generation !== this.languagePlaybackGeneration) return;
        if (this.ws !== socket || !this.isConnected || this.manualStop || this.sessionCompleted) return;
        this.playAudioChunk(buf);
        return;
      }
      try { this.handleControlMessage(JSON.parse(event.data)); } catch { /* ignore malformed frames */ }
    };
    socket.onerror = () => {
      if (this.ws !== socket) return;

      if (this.pendingLanguageRequest) {
        this.stop();
        this.onError?.("Connection failed during language change. Please reconnect.");
        return;
      }
      console.error(`[VoiceStartDiag] websocket_error url=${targetUrl}`);
      // For a negotiated recovery, the close event decides whether transport retry is safe.
      if (this.canRecoverReadContext()) return;
      if (this.initTimeoutTimer) clearTimeout(this.initTimeoutTimer);
      this.initTimeoutTimer = null;
      this.teardownAudio();
      this.setState("error");
      this.onError?.(`Voice server unreachable: Could not connect to WebSocket at ${targetUrl}.`);
    };
    socket.onclose = (event) => {
      if (this.ws !== socket) return;

      const languageSwitchWasPending = Boolean(this.pendingLanguageRequest);
      this.lastWsCloseCode = event.code;
      this.lastWsCloseReason = event.reason || null;
      console.warn(`[VoiceStartDiag] websocket_closed code=${event.code} clean=${event.wasClean}`);
      if (this.initTimeoutTimer) clearTimeout(this.initTimeoutTimer);
      this.initTimeoutTimer = null;
      this.isConnected = false;
      this.teardownAudio();
      if (this.bookingVerificationPending) {
        this.bookingVerificationPending = false;
        this.onBookingVerification?.({ type: "booking_otp_result", status: "expired", message: "Connection ended. Check My Property Visits before requesting a new verification." });
      }
      if (languageSwitchWasPending) {
        this.resumeReadContext = false;
        this.setState("error");
        this.onError?.("Connection ended during language change. Please reconnect.");
        return;
      }

      if (this.resumeReadContext) {
        this.resumeReadContext = false;
        this.setState("error");
        this.onError?.("Search preference recovery unavailable. Start a new conversation and verify any appointment before retrying.");
      } else if (event.code === 1008) {
        this.setState("error");
        this.onError?.(`Session rejected: ${event.reason || "Authentication token invalid or expired"}`);
      } else if (event.code === 1006 && this.canRecoverReadContext()) {
        // One bounded, read-only reconnect. No audio, text, OTP or tool message is replayed.
        this.reconnectAttempts++;
        this.resumeReadContext = true;
        this.startEpoch++;
        this.microphoneRequestPending = false;
        this.ws = null;
        this.setState("connecting");
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null;
          if (this.manualStop || this.sessionCompleted) return;
          this.state = "idle"; // permit start() to establish a new transport
          void this.start();
        }, 1500);
      } else if (
        event.code !== 1000 &&
        this.wasEverConnected &&
        !this.manualStop &&
        !this.sessionCompleted &&
        this.state !== "completed" &&
        this.state !== "error" &&
        this.reconnectAttempts < 2
      ) {
        // The server does not restore the in-memory conversational or OTP state.
        // Never silently reconnect to the same session and present a false continuation.
        this.setState("error");
        this.onError?.("Voice connection interrupted. Check your network and start a new conversation. Verify any appointment in My Property Visits before retrying.");
      } else if (this.state !== "error" && this.state !== "completed") {
        if (event.code !== 1000) {
          this.setState("error");
          this.onError?.(`Voice connection closed unexpectedly (code: ${event.code}).`);
        } else {
          this.setState("completed");
        }
      }
    };
  }

  private canRecoverReadContext(): boolean {
    return this.readRecoverySupported && this.wasEverConnected && !this.resumeReadContext &&
      this.reconnectAttempts === 0 && !this.manualStop && !this.sessionCompleted &&
      this.state !== "completed" && this.state !== "error";
  }

  private async initializeMicrophone(): Promise<void> {
    if (this.driverMode !== "nova_sonic" || typeof navigator === "undefined" || !navigator.mediaDevices || this.mediaStream || this.microphoneRequestPending) return;
    const socket = this.ws;
    const epoch = this.startEpoch;
    this.microphoneRequestPending = true;
    try {
      let stream: MediaStream;
      const supported = typeof navigator.mediaDevices.getSupportedConstraints === "function"
        ? navigator.mediaDevices.getSupportedConstraints()
        : {};
      const baseConstraints: MediaTrackConstraints & { voiceIsolation?: boolean } = {
        channelCount: 1,
        sampleRate: { ideal: 24000 },
        echoCancellation: (supported as any).echoCancellation !== false ? true : undefined,
        noiseSuppression: (supported as any).noiseSuppression !== false ? true : undefined,
        autoGainControl: (supported as any).autoGainControl !== false ? true : undefined,
      };
      if ((supported as any).voiceIsolation) {
        baseConstraints.voiceIsolation = true;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: baseConstraints });
      } catch (initialErr: any) {
        if (initialErr?.name === "OverconstrainedError" || initialErr?.name === "TypeError") {
          try {
            stream = await navigator.mediaDevices.getUserMedia({
              audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
            });
          } catch {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          }
        } else {
          throw initialErr;
        }
      }
      if (this.ws !== socket || epoch !== this.startEpoch || !this.isConnected || this.manualStop || this.sessionCompleted) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      this.mediaStream = stream;
      const primaryTrack = stream.getAudioTracks()[0];
      if (primaryTrack && typeof primaryTrack.getSettings === "function") {
        const settings = primaryTrack.getSettings() as MediaTrackSettings & { voiceIsolation?: boolean };
        this.microphoneCapabilities = {
          echoCancellation: Boolean(settings.echoCancellation),
          noiseSuppression: Boolean(settings.noiseSuppression),
          autoGainControl: Boolean(settings.autoGainControl),
          voiceIsolation: Boolean(settings.voiceIsolation),
          sampleRate: typeof settings.sampleRate === "number" ? settings.sampleRate : null,
          channelCount: typeof settings.channelCount === "number" ? settings.channelCount : null,
        };
      }
      console.info("[VoiceStartDiag] microphone_permission_granted", this.microphoneCapabilities);
      if (this.isMuted) stream.getAudioTracks().forEach((track) => { track.enabled = false; });
      if (!this.isConnected) {
        stream.getTracks().forEach((track) => track.stop());
        this.mediaStream = null;
        return;
      }
      this.setupAudioRecording();
      if (this.firstMicPerf === 0 && typeof performance !== "undefined") {
        this.firstMicPerf = performance.now();
        console.info(`[VoiceTiming] microphone_ready_ms=${Math.round(this.firstMicPerf - this.conversationStartPerf)}`);
      }
      if (this.state !== "speaking" && this.state !== "thinking") this.setState("listening");
    } catch (err: any) {
      if (this.ws !== socket || epoch !== this.startEpoch || !this.isConnected || this.manualStop) return;
      const name = err?.name || "UnknownError";
      const messages: Record<string, string> = {
        NotAllowedError: "Microphone permission was denied. Allow microphone access and retry.",
        PermissionDeniedError: "Microphone permission was denied. Allow microphone access and retry.",
        NotFoundError: "No microphone was found. Connect or enable an audio input device and retry.",
        DevicesNotFoundError: "No microphone was found. Connect or enable an audio input device and retry.",
        NotReadableError: "The microphone is busy or inaccessible. Close other apps using it and retry.",
        SecurityError: "Microphone access requires a secure HTTPS context or localhost.",
      };
      this.setState("error");
      this.onError?.(messages[name] || `Microphone error (${name}): ${err?.message || "unknown error"}`);
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.close(1011, "Microphone unavailable");
      this.teardownAudio();
    } finally {
      if (epoch === this.startEpoch) this.microphoneRequestPending = false;
    }
  }

  private handleControlMessage(msg: any) {
    switch (msg.type) {
      case "session_started":
        if (this.initTimeoutTimer) {
          clearTimeout(this.initTimeoutTimer);
          this.initTimeoutTimer = null;
        }
        if (this.resumeReadContext && msg.read_context_restored !== true) {
          this.resumeReadContext = false;
          this.manualStop = true;
          this.setState("error");
          this.onError?.("Server did not confirm search preference recovery. Start a new conversation.");
          this.teardownAudio();
          this.ws?.close(1000, "Recovery not confirmed");
          break;
        }
        this.readRecoverySupported = msg.read_recovery_supported === true;
        this.resumeReadContext = false;
        this.isConnected = true;
        this.wasEverConnected = true;
        this.lifecyclePhase = "streaming";
        this.lastInteractiveEventAt = Date.now();
        this.lastAudioFrameSentAt = Date.now();
        this.driverMode = String(msg.driver_mode || msg.provider || "").toUpperCase() === "MOCK" || msg.provider === "mock" ? "mock" : "nova_sonic";
        this.onDriverModeChange?.(this.driverMode);
        this.language = msg.language || this.language;
        this.voiceId = msg.voice_id || this.voiceId;
        this.onLanguageChange?.(this.language, this.voiceId);
        if (this.driverMode === "nova_sonic") {
          void this.initializeMicrophone();
          if (this.keepaliveTimer) clearInterval(this.keepaliveTimer);
          this.keepaliveTimer = setInterval(() => this.sendKeepaliveSilenceFrame(), 10000);
        }
        if (typeof performance !== "undefined") {
          console.info(`[VoiceTiming] session_started_ms=${Math.round(performance.now() - this.conversationStartPerf)}`);
        }
        // Await assistant greeting audio; offline preview does not activate the microphone.
        this.onSessionStarted?.(msg.customer_name, msg.session_id);
        const readyEpoch = this.startEpoch;
        setTimeout(() => {
          if (readyEpoch === this.startEpoch && this.isConnected && !this.isPlaying && this.state !== "speaking" && this.state !== "thinking") {
            this.setReadyState();
          }
        }, 3500);
        break;

      case "property_selected":
        this.onPropertySelected?.(msg.project_id, msg.project_name);
        break;

      case "property_location":
        this.onPropertyLocation?.(msg);
        break;

      case "language_changed":
        if (!this.acceptLanguageAcknowledgement(msg)) break;

        if (
            (msg.language && msg.language !== this.language) ||
            (msg.voice_id && msg.voice_id !== this.voiceId)
        ) {
          this.languagePlaybackGeneration++;
          this.stopAudioPlayback("language_changed");

          if (this.state === "speaking" || this.state === "thinking") {
            this.setReadyState();
          }
        }

        this.language = msg.language || this.language;
        this.voiceId = msg.voice_id || this.voiceId;
        this.onLanguageChange?.(this.language, this.voiceId);

        this.onSessionNotice?.("Language changed. Continue with your next question in the selected language.");
        break;

      case "language_change_rejected":
        if (!this.acceptLanguageAcknowledgement(msg)) break;

        if (msg.requires_reconnect === true) this.stop();

        this.onSessionNotice?.(msg.message || "Language change was not accepted.");
        break;

      case "booking_otp_required":
      case "booking_otp_result":
        this.bookingVerificationPending = msg.type === "booking_otp_required" || msg.status === "invalid";
        if (msg.type === "booking_otp_result" && msg.status !== "invalid" && this.isRecoveringStream) {
          this.isRecoveringStream = false;
          this.onSessionNotice?.(null);
        }
        this.onBookingVerification?.(msg);
        break;

      case "tool_call_start":
        if (this.responseAudioTimer) {
          clearTimeout(this.responseAudioTimer);
          this.responseAudioTimer = null;
        }
        this.setState("thinking");
        this.onToolStart?.(msg.tool_name);
        break;

      case "session_notice":
        this.isRecoveringStream = true;
        if (this.responseAudioTimer) {
          clearTimeout(this.responseAudioTimer);
          this.responseAudioTimer = null;
        }
        this.onSessionNotice?.(msg.message || "Reconnecting voice session...");
        break;

      case "voice_quality":
        if (this.manualStop || this.isMuted) {
          break;
        }
        if (msg.state) {
          this.emitAudioQuality(msg.state as AudioQualityState, 0);
        }
        break;

      case "voice_quality_warning":
        if (this.manualStop || this.isMuted || !this.isConnected) {
          break;
        }
        if (msg.state) {
          this.emitAudioQuality(msg.state as AudioQualityState, 0);
        }
        if (msg.message) {
          this.onVoiceQualityWarning?.({
            state: (msg.state as AudioQualityState) || "background_noise",
            message: String(msg.message),
          });
        }
        break;

      case "session_recovered":
        this.isRecoveringStream = false;
        this.assistantTextSeenInTurn = false;
        this.assistantAudioSeen = false;
        if (this.responseAudioTimer) {
          clearTimeout(this.responseAudioTimer);
          this.responseAudioTimer = null;
        }
        this.onSessionNotice?.(null);
        this.setReadyState();
        break;

      case "tool_call_complete": {
        if (this.isRecoveringStream) {
          this.isRecoveringStream = false;
          this.onSessionNotice?.(null);
        }
        const uiTools = new Set(["search_properties", "show_property_images", "query_active_dataset", "query_business_dataset", "show_company_property_images"]);
        const epoch = typeof msg.turn_epoch === "number" ? msg.turn_epoch : undefined;
        if (epoch !== undefined && uiTools.has(msg.tool_name)) {
          if (epoch < this.latestUiToolEpoch) {
            console.warn(`[TurnSyncDiag] Ignoring stale tool_call_complete tool=${msg.tool_name} epoch=${epoch} latest=${this.latestUiToolEpoch}`);
            break;
          }
          this.latestUiToolEpoch = Math.max(this.latestUiToolEpoch, epoch);
        }
        if (msg.tool_name === "show_company_property_images") {
          if (this.cancelledTurnIds.has(String(msg.turn_id)) || (this.latestCompanyUserTurnId && msg.turn_id !== this.latestCompanyUserTurnId)) break;
          this.clearCompanyGallery();
          if (msg.success === true && epoch !== undefined && epoch > 0 && !this.cancelledTurnIds.has(String(msg.turn_id)) && this.isConnected &&
              typeof window !== "undefined" && typeof msg.data?.property_identifier === "string" &&
              /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(msg.data.property_identifier)) {
            try {
              if (window.localStorage.getItem("accessToken") === this.accessToken)
                window.dispatchEvent(new CustomEvent("brainmagic-company-gallery", {detail: {property_identifier: msg.data.property_identifier}}));
            } catch { /* No authenticated browser session; do not display. */ }
          }
          break;
        }
        this.onToolComplete?.(msg.tool_name, msg.success, msg.data || msg, msg.turn_id, epoch);
        if (msg.tool_name === "book_site_visit" && msg.success && msg.data?.saved === true) {
          this.onSiteVisitBooked?.(msg.data || msg);
        }
        break;
      }

      case "transcript":
        if (this.isRecoveringStream) {
          this.isRecoveringStream = false;
          this.onSessionNotice?.(null);
        }
        if (msg.role === "user") {
          if (typeof msg.turn_id === "string") this.latestCompanyUserTurnId=msg.turn_id;
          if (typeof msg.turn_epoch === "number") this.latestUiToolEpoch=Math.max(this.latestUiToolEpoch,msg.turn_epoch);
          this.clearCompanyGallery();
        }
        if (msg.role === "assistant" && msg.turn_id && this.cancelledTurnIds.has(String(msg.turn_id))) {
          console.info(`[TurnSyncDiag] Dropping cancelled assistant transcript turn_id=${msg.turn_id}`);
          break;
        }
        console.info(
          `[VoiceDiagnostic] transcript source=${msg.source || "unspecified"} role=${msg.role || "unknown"} ` +
          `final=${Boolean(msg.is_final)} driver=${this.driverMode} state=${this.state}`,
        );
        this.onTranscript?.(msg.role, msg.delta || "", Boolean(msg.is_final), msg.turn_id);
        if (msg.role === "assistant") {
          if (String(msg.delta || "").trim().length > 0) {
            this.assistantTextSeenInTurn = true;
          }
          if (this.driverMode === "mock" && msg.is_final && String(msg.delta || "").trim()) {
            const turnKey = String(msg.turn_id || `text:${String(msg.delta).trim().toLocaleLowerCase()}`);
            if (!this.spokenMockTurns.has(turnKey)) {
              this.spokenMockTurns.add(turnKey);
              this.speakBrowserPreview(String(msg.delta));
            }
          }
          if (msg.is_final) {
            // End of assistant turn transcript
            if (this.driverMode === "nova_sonic" && this.assistantTextSeenInTurn && !this.assistantAudioSeen && !this.isRecoveringStream) {
              if (this.responseAudioTimer) clearTimeout(this.responseAudioTimer);
              this.responseAudioTimer = setTimeout(() => {
                this.responseAudioTimer = null;
                if (this.isConnected && this.assistantTextSeenInTurn && !this.assistantAudioSeen && !this.isRecoveringStream && !this.manualStop && !this.isPlaying && this.state !== "completed") {
                  if (this.audioContext && this.audioContext.state === "suspended") {
                    void this.audioContext.resume().then(() => {
                      if (this.audioContext?.state === "running") {
                        this.audioPlaybackConfirmed = true;
                        this.onSessionNotice?.(null);
                      } else {
                        this.onSessionNotice?.("Browser paused audio output. Click anywhere on the page to resume speaker playback.");
                      }
                    }).catch(() => {
                      this.onSessionNotice?.("Browser paused audio output. Click anywhere on the page to resume speaker playback.");
                    });
                    return;
                  }
                  if (this.reconnectTimer) {
                    clearTimeout(this.reconnectTimer);
                    this.reconnectTimer = null;
                  }
                  this.setState("error");
                  this.onError?.("Assistant text arrived without audio output. Check the speaker output and reconnect; the voice response was not played.");
                }
              }, 8000);
            }
            if (!this.isPlaying && this.isConnected && this.state !== "completed") {
              this.setReadyState();
            }
          } else if (this.isPlaying) {
            this.setState("speaking");
          }
        } else if (msg.role === "user") {
          this.assistantAudioSeen = false;
          this.assistantTextSeenInTurn = false;
          if (this.responseAudioTimer) {
            clearTimeout(this.responseAudioTimer);
            this.responseAudioTimer = null;
          }
          this.setState("thinking");
        }
        break;

      case "interrupted":
        this.clearCompanyGallery();
        if (msg.turn_id) {
          this.cancelledTurnIds.add(String(msg.turn_id));
        }
        this.providerInterruptTriggers++;
        this.stopAudioPlayback("provider_interrupted");
        this.setReadyState();
        break;

      case "session_warning":
        this.onSessionWarning?.(msg.message || "Conversation will conclude shortly.", msg.remaining_seconds || 30);
        break;

      case "session_completed":
        this.sessionCompleted = true;
        this.manualStop = true;
        this.isConnected = false;
        if (this.reconnectTimer) {
          clearTimeout(this.reconnectTimer);
          this.reconnectTimer = null;
        }
        if (this.responseAudioTimer) {
          clearTimeout(this.responseAudioTimer);
          this.responseAudioTimer = null;
        }
        this.setState("completed");
        this.teardownAudio();
        if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
          try {
            this.ws.close(1000, "Session completed");
          } catch (e) {
            // ignore
          }
        }
        this.onSessionCompleted?.(msg.message || "Conversation completed.");
        break;

      case "error":
        this.isConnected = false;
        this.lifecyclePhase = "error";
        this.lastErrorCode = String(msg.error_type || "VoiceSessionError");
        console.warn("[VoiceClient] Session error diagnostics:", this.getDiagnostics());
        this.setState("error");
        this.teardownAudio();
        if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
          try {
            this.ws.close();
          } catch (e) {
            // ignore
          }
        }
        this.onError?.(msg.message || "Voice session error occurred");
        break;
    }
  }

  private async speakBrowserPreview(text: string): Promise<void> {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      this.onError?.("Offline preview has no browser speech voice available. No remote voice provider was used.");
      if (this.isConnected) this.setState("offline_preview");
      return;
    }
    if (this.previewUtterance) {
      this.previewUtterance.onend = null;
      this.previewUtterance.onerror = null;
    }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = this.language;
    let voices = window.speechSynthesis.getVoices().filter((voice) => voice.localService === true);
    if (!voices.length) {
      await new Promise<void>((resolve) => {
        let onVoicesChanged: (() => void) | undefined;
        const timer = window.setTimeout(() => {
          if (onVoicesChanged) window.speechSynthesis.removeEventListener("voiceschanged", onVoicesChanged);
          resolve();
        }, 1200);
        onVoicesChanged = () => {
          window.clearTimeout(timer);
          window.speechSynthesis.removeEventListener("voiceschanged", onVoicesChanged!);
          resolve();
        };
        window.speechSynthesis.addEventListener("voiceschanged", onVoicesChanged, { once: true });
      });
      voices = window.speechSynthesis.getVoices().filter((voice) => voice.localService === true);
    }
    const selectedVoice = voices.find((voice) => voice.lang.toLowerCase() === this.language.toLowerCase())
      || voices.find((voice) => voice.lang.toLowerCase().startsWith(this.language.slice(0, 2).toLowerCase()));
    if (!selectedVoice) {
      this.onError?.(`No local ${this.language} browser voice is installed. Offline preview will not use a remote voice provider.`);
      if (this.isConnected) this.setState("offline_preview");
      return;
    }
    utterance.voice = selectedVoice;
    this.previewUtterance = utterance;
    this.isPlaying = true;
    utterance.onstart = () => this.setState("speaking");
    utterance.onend = () => {
      window.clearTimeout(startTimer);
      this.previewUtterance = null;
      this.isPlaying = false;
      if (this.isConnected && this.state !== "error" && this.state !== "completed") this.setReadyState();
    };
    utterance.onerror = () => {
      window.clearTimeout(startTimer);
      this.previewUtterance = null;
      this.isPlaying = false;
      this.onError?.("Browser voice preview could not play. Check the browser audio output and local speech voices.");
      if (this.isConnected) this.setReadyState();
    };
    const startTimer = window.setTimeout(() => {
      if (this.previewUtterance === utterance && this.isPlaying) {
        this.previewUtterance = null;
        this.isPlaying = false;
        window.speechSynthesis.cancel();
        this.onError?.("Browser speech did not start. Check autoplay settings and local speech voices.");
        if (this.isConnected) this.setReadyState();
      }
    }, 5000);
    const onStart = utterance.onstart;
    utterance.onstart = (event) => {
      window.clearTimeout(startTimer);
      onStart?.call(utterance, event);
    };
    window.speechSynthesis.speak(utterance);
  }

  private setupAudioRecording() {
    if (!this.mediaStream) return;
    try {
      const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
      if (!this.audioContext) {
        this.audioContext = new AudioCtx({ sampleRate: 24000 });
      }
      if (this.audioContext && this.audioContext.state === "suspended") {
        this.audioContext.resume();
      }

      const source = this.audioContext.createMediaStreamSource(this.mediaStream);
      this.processor = this.audioContext.createScriptProcessor(4096, 1, 1);
      let framesSentCount = 0;

      // Uninterrupted audio capture: continuously stream mic frames as long as connected and not muted.
      // Acoustic Echo Suppression: When the robot is speaking, prevent speaker audio from bleeding
      // into the microphone and triggering false Bedrock interruptions. Send silence frames to maintain stream.
      this.processor.onaudioprocess = (e) => {
        if (this.pendingLanguageRequest) return;
        if (!this.isConnected) return;
        this.lastAudioCaptureAt = Date.now();
        if (this.isMuted || (this.pushToTalkEnabled && !this.pushToTalkActive)) {
          this.sendKeepaliveSilenceFrame();
          return;
        }

        const inputData = e.inputBuffer.getChannelData(0);
        const actualRate = e.inputBuffer.sampleRate || this.audioContext?.sampleRate || 24000;
        let channelData = inputData;

        // Sample rate matching: ensure transmitted PCM is strictly 24000 Hz matching backend expectation
        if (actualRate !== 24000 && actualRate > 0) {
          const ratio = 24000 / actualRate;
          const targetLength = Math.round(inputData.length * ratio);
          const resampled = new Float32Array(targetLength);
          for (let i = 0; i < targetLength; i++) {
            const srcIdx = i / ratio;
            const idx = Math.floor(srcIdx);
            const frac = srcIdx - idx;
            if (idx >= inputData.length - 1) {
              resampled[i] = inputData[inputData.length - 1];
            } else {
              resampled[i] = inputData[idx] * (1 - frac) + inputData[idx + 1] * frac;
            }
          }
          channelData = resampled;
        }

        let sumSquares = 0;
        for (let i = 0; i < channelData.length; i++) {
          sumSquares += channelData[i] * channelData[i];
        }
        const frameRms = Math.sqrt(sumSquares / channelData.length);

        if (this.isPlaying) {
          // Acoustic Echo Suppression & Natural Barge-In:
          // Grace period: allow browser AEC filter to adapt to speaker output before checking barge-in
          const timeSincePlaybackStart = Date.now() - this.playbackStartTime;
          const isGracePeriod = timeSincePlaybackStart < this.echoGracePeriodMs;
          const bargeInThreshold = isGracePeriod ? Math.max(0.24, this.bargeInRmsThreshold + 0.08) : this.bargeInRmsThreshold;

          if (frameRms > bargeInThreshold) {
            this.vocalBargeInFrames++;
          } else {
            this.vocalBargeInFrames = 0;
          }

          // Require sustained vocal energy across consecutive frames to confirm real customer barge-in
          if (this.vocalBargeInFrames >= this.bargeInConsecutiveFrames) {
            console.log(`[VoiceClient] Natural customer barge-in confirmed (RMS=${frameRms.toFixed(3)}). Interrupting assistant playback.`);
            this.localBargeInTriggers++;
            this.vocalBargeInFrames = 0;
            this.lastStopPlaybackReason = "local_barge_in";
            this.interrupt();
            // Allow this frame to fall through and be streamed to the backend as customer speech
          } else {
            // Send silence frames to maintain stream continuity without echo feedback
            const zeroPcm = new Int16Array(channelData.length);
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
              this.ws.send(zeroPcm.buffer);
              this.lastAudioFrameSentAt = Date.now();
              this.silenceFramesSentCount++;
            }
            return;
          }
        } else {
          // Adaptive noise-floor estimation & conservative single-speaker focus gate
          const snrDb = 20 * Math.log10((frameRms + 1e-6) / (this.noiseFloorRms + 1e-6));
          const isClearSpeech = snrDb >= 6.0 && frameRms >= 0.020;
          if (isClearSpeech) {
            this.speechHangoverFrames = 6;
            this.noisyFloorFrames = Math.max(0, this.noisyFloorFrames - 1);
          } else {
            if (this.speechHangoverFrames > 0) {
              this.speechHangoverFrames--;
            }
            // Update running noise floor slowly when frame is not loud speech
            if (frameRms < Math.max(0.06, this.noiseFloorRms * 2.2)) {
              const alpha = frameRms < this.noiseFloorRms ? 0.15 : 0.04;
              this.noiseFloorRms = this.noiseFloorRms * (1 - alpha) + frameRms * alpha;
            }
            if (this.noiseFloorRms >= 0.024) {
              this.noisyFloorFrames++;
            } else {
              this.noisyFloorFrames = Math.max(0, this.noisyFloorFrames - 1);
            }
          }

          let qualityState: AudioQualityState = "voice_clear";
          if (this.noisyFloorFrames >= 6) {
            qualityState = "background_noise";
          } else if (!isClearSpeech && frameRms > 0.015 && snrDb < 5.0 && this.speechHangoverFrames === 0) {
            qualityState = "speak_clearly";
          }
          this.sendAudioQualityTelemetry(qualityState, frameRms, snrDb);

          // If background noise floor is elevated and frame is non-speech without hangover, send silence
          // instead of streaming steady fan/traffic/distant chatter to Nova Sonic, while preserving soft onsets.
          if (!this.pushToTalkEnabled && this.noiseFloorRms >= 0.028 && !isClearSpeech && this.speechHangoverFrames === 0 && frameRms < Math.min(0.034, this.noiseFloorRms * 1.35)) {
            const zeroPcm = new Int16Array(channelData.length);
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
              this.ws.send(zeroPcm.buffer);
              this.lastAudioFrameSentAt = Date.now();
              this.silenceFramesSentCount++;
            }
            return;
          }
        }

        // Convert Float32 to 16-bit Linear PCM at guaranteed 24000 Hz (with soft-clipping guard)
        const pcm16 = new Int16Array(channelData.length);
        for (let i = 0; i < channelData.length; i++) {
          const s = Math.max(-1, Math.min(1, channelData[i]));
          pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
        }

        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(pcm16.buffer);
          this.lastAudioFrameSentAt = Date.now();
          this.audioFramesSentCount++;
          framesSentCount++;
          if (framesSentCount <= 3 || framesSentCount % 50 === 0) {
            console.log(`[VoiceClient] Streaming mic frame #${framesSentCount} (${pcm16.byteLength} bytes at 24kHz)`);
          }
        }
      };

      if (typeof this.audioContext.createBiquadFilter === "function") {
        this.highpassFilterNode = this.audioContext.createBiquadFilter();
        this.highpassFilterNode.type = "highpass";
        this.highpassFilterNode.frequency.value = 85;
        this.highpassFilterNode.Q.value = 0.707;
        source.connect(this.highpassFilterNode);
        this.highpassFilterNode.connect(this.processor);
      } else {
        source.connect(this.processor);
      }
      // Connect to mute GainNode (gain=0) to keep processor active without feeding mic audio back into speakers!
      this.muteGainNode = this.audioContext.createGain();
      this.muteGainNode.gain.value = 0;
      this.processor.connect(this.muteGainNode);
      this.muteGainNode.connect(this.audioContext.destination);
    } catch (e) {
      console.error("Audio recording setup failure:", e);
    }
  }

  private playAudioChunk(arrayBuffer: ArrayBuffer) {
    // Mock PCM consists of synthetic tones, not spoken language. Browser TTS speaks
    // the mock assistant transcript instead, keeping offline mode clearly distinct.
    if (this.driverMode === "mock") return;
    if (this.isRecoveringStream) {
      this.isRecoveringStream = false;
      this.onSessionNotice?.(null);
    }
    this.audioChunksReceived++;
    this.audioBytesReceived += arrayBuffer.byteLength;
    this.assistantAudioSeen = true;
    if (this.firstAudioPerf === 0 && typeof performance !== "undefined") {
      this.firstAudioPerf = performance.now();
      console.info(`[VoiceTiming] first_nova_audio_ms=${Math.round(this.firstAudioPerf - this.conversationStartPerf)}`);
    }
    if (this.responseAudioTimer) {
      clearTimeout(this.responseAudioTimer);
      this.responseAudioTimer = null;
    }
    if (!this.audioContext) {
      const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
      this.audioContext = new AudioCtx({ sampleRate: 24000 });
    }
    if (this.audioContext && this.audioContext.state === "suspended") {
      if (!this.audioResumeHooked && typeof window !== "undefined") {
        this.audioResumeHooked = true;
        const resumeOnGesture = () => {
          this.audioResumeHooked = false;
          if (this.audioContext && this.audioContext.state === "suspended") {
            void this.audioContext.resume().then(() => {
              if (this.audioContext?.state === "running") {
                this.audioPlaybackConfirmed = true;
                this.onSessionNotice?.(null);
              }
            }).catch(() => {});
          }
        };
        window.addEventListener("pointerdown", resumeOnGesture, { once: true });
        window.addEventListener("keydown", resumeOnGesture, { once: true });
      }
      void this.audioContext.resume().then(() => {
        if (this.audioContext?.state === "running") {
          this.audioPlaybackConfirmed = true;
          this.onSessionNotice?.(null);
        } else {
          this.onSessionNotice?.("Audio output is paused by browser. Click anywhere to resume speaker playback.");
        }
      }).catch(() => {
        this.onSessionNotice?.("Audio output is paused by browser. Click anywhere to resume speaker playback.");
      });
    } else if (this.audioContext && this.audioContext.state === "running") {
      this.audioPlaybackConfirmed = true;
    }

    if (!this.analyserNode && this.audioContext) {
      this.analyserNode = this.lipSyncEngine.attachToContext(this.audioContext);
      this.analyserNode.connect(this.audioContext.destination);
    }

    try {
      // Decode 16-bit PCM buffer into Web Audio API AudioBuffer
      const int16Array = new Int16Array(arrayBuffer);
      if (int16Array.length === 0) return;

      if (this.activeSources.length === 0 && !this.isPlaying && this.firstAudioReceiptPerfMs === null) {
        this.firstAudioReceiptPerfMs = performance.now();
        this.firstPlaybackStartPerfMs = null;
        console.debug(
          `[PerfDiag] browser_audio_first_chunk_rx session=${this.sessionId} at_ms=${this.firstAudioReceiptPerfMs.toFixed(2)} bytes=${arrayBuffer.byteLength}`
        );
      }

      const float32Array = new Float32Array(int16Array.length);
      for (let i = 0; i < int16Array.length; i++) {
        float32Array[i] = int16Array[i] / 32768.0;
      }

      const audioBuffer = this.audioContext.createBuffer(1, float32Array.length, 24000);
      audioBuffer.getChannelData(0).set(float32Array);

      // Web Audio timeline gapless scheduling for smooth, continuous, uninterrupted playback
      const currentTime = this.audioContext.currentTime;
      let startTime = this.scheduledEndTime;
      if (startTime < currentTime + 0.02) {
        startTime = currentTime + 0.04;
      }

      const source = this.audioContext.createBufferSource();
      source.buffer = audioBuffer;

      // Connect source to analyserNode (which outputs to audioContext.destination)
      if (this.analyserNode) {
        source.connect(this.analyserNode);
      } else {
        source.connect(this.audioContext.destination);
      }

      source.start(startTime);
      if (this.firstPlaybackStartPerfMs === null) {
        this.firstPlaybackStartPerfMs = performance.now();
        const scheduleOffsetMs = Math.max(0, (startTime - currentTime) * 1000);
        const rxToStartMs =
          this.firstAudioReceiptPerfMs !== null
            ? Math.max(0, this.firstPlaybackStartPerfMs - this.firstAudioReceiptPerfMs)
            : 0;
        console.debug(
          `[PerfDiag] browser_audio_playback_scheduled session=${this.sessionId} schedule_offset_ms=${scheduleOffsetMs.toFixed(2)} rx_to_schedule_ms=${rxToStartMs.toFixed(2)}`
        );
      }
      this.scheduledEndTime = startTime + audioBuffer.duration;
      this.audioBuffersScheduled++;
      this.scheduledPlaybackDurationSec += audioBuffer.duration;
      this.activeSources.push(source);

      source.onended = () => {
        const idx = this.activeSources.indexOf(source);
        if (idx !== -1) {
          this.activeSources.splice(idx, 1);
          this.audioBuffersCompleted++;
        }
        if (
          this.activeSources.length === 0 &&
          this.audioContext &&
          this.audioContext.currentTime >= this.scheduledEndTime - 0.08
        ) {
          if (this.firstPlaybackStartPerfMs !== null && this.audioPlaybackConfirmed) {
            const playbackCompleteMs = Math.max(0, performance.now() - this.firstPlaybackStartPerfMs);
            console.debug(
              `[PerfDiag] browser_audio_playback_complete session=${this.sessionId} duration_ms=${playbackCompleteMs.toFixed(2)}`
            );
          }
          this.firstAudioReceiptPerfMs = null;
          this.firstPlaybackStartPerfMs = null;
          this.isPlaying = false;
          this.vocalBargeInFrames = 0;
          this.lipSyncEngine.reset();
          if (this.isConnected && this.state !== "completed" && this.state !== "error") {
            this.setState("listening");
          }
        }
      };

      if (!this.isPlaying) {
        this.playbackStartTime = Date.now();
      }
      this.isPlaying = true;
      this.setState("speaking");

      if (this.playbackEndTimer) {
        clearTimeout(this.playbackEndTimer);
      }

      const remainingMs = Math.max(0, (this.scheduledEndTime - currentTime) * 1000);
      this.playbackEndTimer = setTimeout(() => {
        if (
          this.activeSources.length === 0 ||
          (this.audioContext && this.audioContext.currentTime >= this.scheduledEndTime - 0.08)
        ) {
          this.isPlaying = false;
          this.vocalBargeInFrames = 0;
          this.lipSyncEngine.reset();
          if (this.isConnected && this.state !== "completed" && this.state !== "error") {
            this.setState("listening");
          }
        }
      }, remainingMs + 100);
    } catch (err) {
      this.audioDecodeFailures++;
      console.error("Error decoding PCM audio frame:", err);
      this.setState("error");
      this.onError?.("Assistant audio could not be decoded for playback. Check the browser audio output and reconnect.");
    }
  }

  public getAudioDiagnostics() {
    return {
      audioChunksReceived: this.audioChunksReceived,
      audioBytesReceived: this.audioBytesReceived,
      audioBuffersScheduled: this.audioBuffersScheduled,
      audioBuffersCompleted: this.audioBuffersCompleted,
      audioBuffersCancelled: this.audioBuffersCancelled,
      scheduledPlaybackDurationSec: Number(this.scheduledPlaybackDurationSec.toFixed(3)),
      audioContextState: this.audioContext ? this.audioContext.state : "uninitialized",
      audioDecodeFailures: this.audioDecodeFailures,
      localBargeInTriggers: this.localBargeInTriggers,
      providerInterruptTriggers: this.providerInterruptTriggers,
      lastStopPlaybackReason: this.lastStopPlaybackReason,
      lastWsCloseCode: this.lastWsCloseCode,
      lastWsCloseReason: this.lastWsCloseReason,
    };
  }

  private stopAudioPlayback(reason?: string) {
    if (reason) {
      this.lastStopPlaybackReason = reason;
    } else if (!this.lastStopPlaybackReason) {
      this.lastStopPlaybackReason = "explicit_interrupt";
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
    this.previewUtterance = null;
    if (this.playbackEndTimer) {
      clearTimeout(this.playbackEndTimer);
      this.playbackEndTimer = null;
    }
    const cancelledNow = this.activeSources.length;
    if (cancelledNow > 0) {
      this.audioBuffersCancelled += cancelledNow;
    }
    for (const src of this.activeSources) {
      try {
        src.onended = null;
        src.stop();
        src.disconnect();
      } catch (e) {
        // ignore already stopped
      }
    }
    this.activeSources = [];
    this.audioQueue = [];
    this.scheduledEndTime = 0;
    this.isPlaying = false;
    this.vocalBargeInFrames = 0;
    this.lipSyncEngine.reset();
    console.info(
      `[AudioDiag] stop reason=${this.lastStopPlaybackReason} rx_chunks=${this.audioChunksReceived} rx_bytes=${this.audioBytesReceived} ` +
      `scheduled=${this.audioBuffersScheduled} completed=${this.audioBuffersCompleted} cancelled=${this.audioBuffersCancelled} ` +
      `ctx=${this.audioContext ? this.audioContext.state : "none"}`,
    );
  }

  public interrupt() {
    if (this.pendingLanguageRequest) return;
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.stopAudioPlayback();
      this.ws.send(JSON.stringify({ type: "interrupt" }));
      this.setState("interrupted");
    }
  }

  public stop() {
    this.startEpoch++;
    this.microphoneRequestPending = false;
    this.manualStop = true;
    this.resumeReadContext = false;
    this.bookingVerificationPending = false;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.isConnected = false;
    const socket = this.ws;
    this.ws = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      if (socket.readyState === WebSocket.OPEN) {
        try { socket.send(JSON.stringify({ type: "stop" })); } catch { /* socket is already closing */ }
      }
      if (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING) {
        try { socket.close(1000, "Client stopped"); } catch { /* ignore closed socket */ }
      }
    }
    this.teardownAudio();
    this.setState("completed");
  }

  private teardownAudio() {
    this.clearLanguageRequest();
    this.languagePlaybackGeneration++;
    if (this.keepaliveTimer) {
      clearInterval(this.keepaliveTimer);
      this.keepaliveTimer = null;
    }
    if (this.responseAudioTimer) {
      clearTimeout(this.responseAudioTimer);
      this.responseAudioTimer = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
    if (this.initTimeoutTimer) {
      clearTimeout(this.initTimeoutTimer);
      this.initTimeoutTimer = null;
    }
    if (this.processor) {
      this.processor.disconnect();
      this.processor = null;
    }
    if (this.highpassFilterNode) {
      this.highpassFilterNode.disconnect();
      this.highpassFilterNode = null;
    }
    this.pushToTalkActive = false;
    this.speechHangoverFrames = 0;
    this.noisyFloorFrames = 0;
    this.lastAudioQualityState = "voice_clear";
    if (this.muteGainNode) {
      this.muteGainNode.disconnect();
      this.muteGainNode = null;
    }
    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop());
      this.mediaStream = null;
    }
    this.stopAudioPlayback();
    this.lipSyncEngine.disconnect();
    this.analyserNode = null;
    if (this.audioContext && this.audioContext.state !== "closed") {
      this.audioContext.close();
      this.audioContext = null;
    }
    this.isConnected = false;
  }
}
