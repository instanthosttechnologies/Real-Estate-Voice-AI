"use client";

import React, { useCallback, useEffect, useState, useRef } from "react";
import { useRouter } from "next/navigation";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import BookingVerification, {type BookingChallengeInfo} from "@/components/BookingVerification";
import { VisitorPass } from "@/components/VisitorPass";
import { RobotAvatar3D } from "@/components/RobotAvatar3D";
import { PropertyImageGallery, PropertyGalleryData } from "@/components/PropertyImageGallery";
import { VoiceClient, VoiceState } from "@/lib/voice-client";
import { RobotState, mapBackendEventToRobotState, ROBOT_STATE_CONFIGS } from "@/lib/robot-state-machine";
import { useAuth } from "@/lib/auth-context";
import { clearStoredSession, getValidAccessToken, api } from "@/lib/api";
import {
  attachRichPartToAssistantTurn,
  formatTranscriptText,
  richPartIdentityKey,
  updateLiveTranscript,
  type LiveTranscriptMessage,
  type TranscriptRichPart,
} from "@/lib/live-transcript";
import {
  formatExactInrPrice,
  getCanonicalProjectId,
  getPropertyImageUrl,
  isApprovedIllustrativePropertyImage,
  isVerifiedOfficialPropertyPhoto,
  getVerifiedPropertyFeatures,
  isVerifiedOfficialImageSet,
  normalizeActualProjectRecommendations,
  type CatalogueProperty,
} from "@/lib/property-catalogue";
import {
  Mic,
  MicOff,
  PhoneOff,
  Calendar,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
  Info,
  Radio,
  Clock,
  Bot,
  User,
  ArrowDown,
  MessageSquare,
  Trash2,
  RefreshCw,
  CheckSquare,
  Square,
  MapPin,
  Building2,
  Home,
  Briefcase,
  Factory,
  Tag,
  BadgePercent,
  Layers3,
  AudioLines,
  Download,
} from "lucide-react";

function PropertyCatalogueImage({ property }: { property: CatalogueProperty }) {
  const inlineUrl = getPropertyImageUrl(property);
  const [imageUrl, setImageUrl] = useState<string | null>(inlineUrl || null);
  const [imageAlt, setImageAlt] = useState(
    `${property.project_name} property image`,
  );
  const [failed, setFailed] = useState(false);
  const projectId = getCanonicalProjectId(property);

  useEffect(() => {
    let active = true;
    if (inlineUrl) {
      setImageUrl(inlineUrl);
      const candidate = property.images?.find((image: any) => image?.url === inlineUrl);
      setImageAlt(
        candidate?.is_illustrative || String(candidate?.image_mode || "").toUpperCase().includes("ILLUSTRATIVE")
          ? `Illustrative reference image for ${property.project_name}; not a photograph of the actual property`
          : `${property.project_name} property exterior image`,
      );
      setFailed(false);
      return () => { active = false; };
    }
    setImageUrl(null);
    setFailed(false);
    if (!projectId) return () => { active = false; };
    api.customer.getPropertyImages(projectId).then((data) => {
      if (!active || data?.project_id !== projectId) return;
      const image = (data.images || []).find((candidate: any) =>
        candidate.project_id === projectId &&
        (
          property.is_updated_catalog === true
            ? (
                candidate.category === "front_elevation" &&
                candidate.url === property.front_elevation_url &&
                isApprovedIllustrativePropertyImage(candidate)
              )
            : (
                isVerifiedOfficialPropertyPhoto(candidate) &&
                /^https?:\/\//i.test(candidate.url || "")
              )
        )
      );
      if (image) {
        setImageUrl(image.url);
        setImageAlt(
          image.is_illustrative || String(image.image_mode || "").toUpperCase().includes("ILLUSTRATIVE")
            ? `Illustrative reference image for ${property.project_name}; not a photograph of the actual property`
            : `${property.project_name} property exterior image`,
        );
      }
      else setFailed(true);
    }).catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [projectId, inlineUrl]);

  if (failed) {
    return (
      <div className="flex h-full w-full items-center justify-center bg-slate-100 px-3 text-center text-xs text-slate-500" aria-label="Property image unavailable">
        <span>Property image unavailable</span>
      </div>
    );
  }
  if (!imageUrl) return <div className="h-full w-full animate-pulse bg-slate-100" aria-label="Loading property photo" />;
  return <img src={imageUrl} alt={imageAlt} loading="eager"
    className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"
    onError={() => setFailed(true)} />;
}

export default function CustomerPortal() {
  const router = useRouter();
  const { session } = useAuth();
  const [conversationStarted, setConversationStarted] = useState(false);
  const [conversationSessionId, setConversationSessionId] = useState<string | null>(null);
  const [conversationStartedAt, setConversationStartedAt] = useState<Date | null>(null);
  const [customerDisplayName, setCustomerDisplayName] = useState(session?.fullName || "Valued Customer");
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [driverMode, setDriverMode] = useState<"mock" | "nova_sonic" | null>(null);
  const [robotState, setRobotState] = useState<RobotState>("IDLE");
  const [isMuted, setIsMuted] = useState(false);
  const [mouthOpen, setMouthOpen] = useState(0);
  const [mouthWidth, setMouthWidth] = useState(0.5);
  const [audioLevel, setAudioLevel] = useState(0);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [sessionWarning, setSessionWarning] = useState<string | null>(null);
  const [sessionCompletedMessage, setSessionCompletedMessage] = useState<string | null>(null);
  const [conversationPdfError, setConversationPdfError] = useState<string | null>(null);
  const [siteVisitBooking, setSiteVisitBooking] = useState<any | null>(null);
  const [bookingChallenge, setBookingChallenge] = useState<BookingChallengeInfo | null>(null);
  const [bookingVerificationStatus, setBookingVerificationStatus] = useState("");
  const [bookingVerificationBusy, setBookingVerificationBusy] = useState(false);
  const [bookingNotice, setBookingNotice] = useState("");
  const bookingMuteRef = useRef<boolean | null>(null);
  const autoStartRef = useRef(false);
  const [propertyLocation, setPropertyLocation] = useState<any | null>(null);
  const [myPropertyVisits, setMyPropertyVisits] = useState<any[]>([]);
  const [visitsLoading, setVisitsLoading] = useState<boolean>(false);
  const [visitsError, setVisitsError] = useState<string | null>(null);
  const [rescheduleVisit, setRescheduleVisit] = useState<any | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState<string>("");
  const [rescheduleTime, setRescheduleTime] = useState<string>("11:00 AM - 12:00 PM");
  const [rescheduleReason, setRescheduleReason] = useState<string>("");
  const [cancelVisit, setCancelVisit] = useState<any | null>(null);
  const [cancelReason, setCancelReason] = useState<string>("");
  const [visitActionLoading, setVisitActionLoading] = useState<boolean>(false);
  const [visitActionError, setVisitActionError] = useState<string | null>(null);
  const loadMyPropertyVisits = useCallback(async () => {
    setVisitsLoading(true);
    setVisitsError(null);
    try {
      const list = await api.customer.getMyAppointments();
      setMyPropertyVisits(Array.isArray(list) ? list : []);
    } catch (err: any) {
      setVisitsError(err?.message || "Unable to load your property visits right now. Please refresh.");
    } finally {
      setVisitsLoading(false);
    }
  }, []);
  const handleCustomerReschedule = useCallback(async () => {
    if (!rescheduleVisit?.id || !rescheduleDate || !rescheduleTime) return;
    setVisitActionLoading(true);
    setVisitActionError(null);
    try {
      await api.appointments.reschedule(rescheduleVisit.id, {
        new_visit_date: rescheduleDate,
        new_visit_time: rescheduleTime,
        reschedule_reason: rescheduleReason.trim() || undefined,
      });
      setRescheduleVisit(null);
      setRescheduleReason("");
      await loadMyPropertyVisits();
    } catch (err: any) {
      setVisitActionError(err?.message || "Failed to reschedule appointment.");
    } finally {
      setVisitActionLoading(false);
    }
  }, [rescheduleVisit, rescheduleDate, rescheduleTime, rescheduleReason, loadMyPropertyVisits]);
  const handleCustomerCancel = useCallback(async () => {
    if (!cancelVisit?.id) return;
    setVisitActionLoading(true);
    setVisitActionError(null);
    try {
      await api.appointments.cancel(cancelVisit.id, cancelReason.trim() || undefined);
      setCancelVisit(null);
      setCancelReason("");
      await loadMyPropertyVisits();
    } catch (err: any) {
      setVisitActionError(err?.message || "Failed to cancel appointment.");
    } finally {
      setVisitActionLoading(false);
    }
  }, [cancelVisit, cancelReason, loadMyPropertyVisits]);
  useEffect(() => {
    void loadMyPropertyVisits();
  }, [loadMyPropertyVisits]);
  const [activeGallery, setActiveGallery] = useState<PropertyGalleryData | null>(null);

  // Recommended properties with checkboxes & primary selection
  const [recommendedProperties, setRecommendedProperties] = useState<CatalogueProperty[]>([]);
  const recommendedPropertiesRef = useRef<CatalogueProperty[]>([]);
  const [selectedPropertyIds, setSelectedPropertyIds] = useState<Set<string>>(new Set());
  const [primarySelectedProperty, setPrimarySelectedProperty] = useState<any | null>(null);
  const [visiblePropertyCount, setVisiblePropertyCount] = useState(9);
  const selectedPropertyDetailsRef = useRef<HTMLDivElement | null>(null);
  const [activeOffers, setActiveOffers] = useState<any[]>([]);

  // Live conversation transcripts
  const [transcripts, setTranscripts] = useState<LiveTranscriptMessage[]>([]);
  const [inlineVisibleCounts, setInlineVisibleCounts] = useState<Record<string, number>>({});
  const [expandedPropertyDetails, setExpandedPropertyDetails] = useState<Record<string, boolean>>({});
  const transcriptsRef = useRef<LiveTranscriptMessage[]>([]);
  const pendingRichPartsRef = useRef<Array<{ part: TranscriptRichPart; turnId?: string }>>([]);
  const [userScrolledUp, setUserScrolledUp] = useState(false);
  const transcriptScrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    recommendedPropertiesRef.current = recommendedProperties;
  }, [recommendedProperties]);

  const voiceClientRef = useRef<VoiceClient | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const initWatchdogRef = useRef<NodeJS.Timeout | null>(null);

  const handleTogglePropertySelection = async (property: any) => {
    const pid = getCanonicalProjectId(property);
    if (!pid) return;

    const isCurrentlyChecked = selectedPropertyIds.has(pid);
    const nextSet = new Set(selectedPropertyIds);

    if (isCurrentlyChecked) {
      nextSet.delete(pid);
      setSelectedPropertyIds(nextSet);
      if (primarySelectedProperty?.project_id === pid) {
        const nextPrimary = recommendedProperties.find((p) => nextSet.has(getCanonicalProjectId(p) || ""));
        setPrimarySelectedProperty(nextPrimary || null);
        if (nextPrimary) {
          const nextPid = getCanonicalProjectId(nextPrimary);
          if (!nextPid) return;
          voiceClientRef.current?.selectProperty(nextPid);
          try {
            const imgData = await api.customer.getPropertyImages(nextPid);
            if (imgData && imgData.images && imgData.images.length > 0) {
              setActiveGallery(imgData);
            }
          } catch (e) {}
          try {
            const offersData = await api.customer.getPropertyOffers(nextPid);
            setActiveOffers(offersData || []);
          } catch (e) {
            setActiveOffers([]);
          }
        } else {
          setActiveOffers([]);
        }
      }
    } else {
      nextSet.add(pid);
      setSelectedPropertyIds(nextSet);
      setPrimarySelectedProperty(property);
      voiceClientRef.current?.selectProperty(pid);
      // Load corresponding pictures for newly selected primary property
      try {
        const imgData = await api.customer.getPropertyImages(pid);
        if (imgData && imgData.images && imgData.images.length > 0) {
          setActiveGallery(imgData);
        }
      } catch (e) {}
      // Load verified offers for newly selected primary property
      try {
        const offersData = await api.customer.getPropertyOffers(pid);
        setActiveOffers(offersData || []);
      } catch (e) {
        setActiveOffers([]);
      }
    }
  };

  const handleSelectRecommendedProperty = async (property: CatalogueProperty, showPictures = true) => {
    const projectId = getCanonicalProjectId(property);
    if (!projectId) return;

    setSelectedPropertyIds((previous) => new Set(previous).add(projectId));
    setPrimarySelectedProperty(property);
    voiceClientRef.current?.selectProperty(projectId);

    try {
      const offersData = await api.customer.getPropertyOffers(projectId);
      setActiveOffers(offersData || []);
    } catch {
      setActiveOffers([]);
    }

    if (showPictures) {
      try {
        const imageData = await api.customer.getPropertyImages(projectId);
        if (imageData?.images?.length) setActiveGallery(imageData);
        else setActiveGallery(null);
      } catch {
        setActiveGallery(null);
      }
    }
  };


  useEffect(() => {
    if (session?.fullName) {
      setCustomerDisplayName(session.fullName);
    }
  }, [session?.fullName]);

  useEffect(() => {
    return () => {
      // React Strict Mode replays effect cleanup in Development. Release session
      // resources here without changing the visible initial/ended UI state.
      if (initWatchdogRef.current) {
        clearTimeout(initWatchdogRef.current);
        initWatchdogRef.current = null;
      }
      voiceClientRef.current?.stop();
      voiceClientRef.current = null;
    };
  }, []);

  // Real-time lip-sync sampling loop when session active
  useEffect(() => {
    const updateLipSync = () => {
      if (voiceClientRef.current) {
        const frame = voiceClientRef.current.getLipSyncFrame();
        setMouthOpen(frame.mouthOpen);
        setMouthWidth(frame.mouthWidth);
        setAudioLevel(frame.audioLevel);

        if (voiceState === "speaking" && frame.isSpeaking) {
          setRobotState("SPEAKING");
        }
      }
      animFrameRef.current = requestAnimationFrame(updateLipSync);
    };

    animFrameRef.current = requestAnimationFrame(updateLipSync);

    return () => {
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current);
    };
  }, [voiceState]);

  // Auto-scroll transcript container unless customer scrolled up
  useEffect(() => {
    if (!userScrolledUp && transcriptScrollRef.current) {
      transcriptScrollRef.current.scrollTo({
        top: transcriptScrollRef.current.scrollHeight,
        behavior: "auto",
      });
    }
  }, [transcripts, userScrolledUp]);

  const attachOrQueueRichPart = (part: TranscriptRichPart, targetTurnId?: string) => {
    const current = transcriptsRef.current;
    const matchedAssistant = targetTurnId
      ? [...current].reverse().find((m) => m.role === "assistant" && m.turnId === targetTurnId)
      : undefined;
    const last = current[current.length - 1];
    if (matchedAssistant) {
      const updated = attachRichPartToAssistantTurn(current, part, matchedAssistant.id, targetTurnId);
      transcriptsRef.current = updated;
      setTranscripts(updated);
      return;
    }
    if (last && last.role === "assistant") {
      const updated = attachRichPartToAssistantTurn(current, part, last.id, targetTurnId || last.turnId);
      transcriptsRef.current = updated;
      setTranscripts(updated);
      return;
    }
    const partKey = richPartIdentityKey(part);
    if (part.kind === "catalogue") {
      // A newer search completion before assistant speech supersedes any un-spoken intermediate catalogue.
      pendingRichPartsRef.current = pendingRichPartsRef.current.filter((queued) => queued.part.kind !== "catalogue");
      pendingRichPartsRef.current.push({ part, turnId: targetTurnId });
      return;
    }
    if (!pendingRichPartsRef.current.some((queued) => richPartIdentityKey(queued.part) === partKey)) {
      pendingRichPartsRef.current.push({ part, turnId: targetTurnId });
    }
  };

  const downloadConversationPdf = async () => {
    const sourceEntries = transcriptsRef.current.length ? transcriptsRef.current : transcripts;
    const entries = sourceEntries.filter((entry) => String(entry?.text ?? "").trim().length > 0);
    if (!entries.length) {
      setConversationPdfError("No conversation transcript is available to export yet.");
      return;
    }
    setConversationPdfError(null);
    try {
      const profile = await api.customer.getProfile().catch(() => ({} as Record<string, any>));
      const { buildConversationPdf } = await import("@/lib/conversation-pdf");
      const doc = buildConversationPdf({
        entries,
        sessionId: conversationSessionId,
        startedAt: conversationStartedAt,
        profile: profile && typeof profile === "object" ? profile : {},
        fallbackName: session?.fullName || customerDisplayName,
        fallbackPhone: session?.phone,
        fallbackEmail: session?.email,
      });
      const safeReference = (conversationSessionId || "conversation").replace(/[^a-zA-Z0-9_-]/g, "_");
      const filename = `conversation-${safeReference}.pdf`;
      try {
        doc.save(filename);
      } catch {
        const blob = doc.output("blob");
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch (err) {
      const errorName = err instanceof Error ? err.name : typeof err;
      const errorMessage = err instanceof Error ? err.message : "unknown_pdf_error";
      console.error("[ConversationPdfDiag] export_failed", { errorName, errorMessage, entryCount: entries.length });
      setConversationPdfError("Unable to create the conversation PDF. Please try again.");
    }
  };

  const handleStartSession = async () => {
    console.info("[VoiceStartDiag] start_button_clicked");
    const validToken = await getValidAccessToken();
    if (!validToken) {
      console.warn("[VoiceStartDiag] authentication_check_failed");
      setErrorMessage("Your session has expired. Please complete customer onboarding again.");
      setRobotState("ERROR");
      clearStoredSession();
      setTimeout(() => {
        router.push("/");
      }, 1500);
      return;
    }
    console.info("[VoiceStartDiag] authentication_check_passed");

    if (voiceClientRef.current) {
      try {
        voiceClientRef.current.stop();
      } catch {
        // ignore cleanup error
      }
      voiceClientRef.current = null;
    }

    setConversationStarted(true);
    setErrorMessage(null);
    setSessionWarning(null);
    setSessionCompletedMessage(null);
    setSiteVisitBooking(null);
    setBookingChallenge(null);
    setBookingNotice("");
    setBookingVerificationBusy(false);
    bookingMuteRef.current = null;
    setRobotState("CONNECTING");
    setDriverMode(null);

    // Clear transcript for new session
    transcriptsRef.current = [];
    setTranscripts([]);
    pendingRichPartsRef.current = [];
    setUserScrolledUp(false);

    // Watchdog: If session does not connect within 12 seconds, abort and report error
    if (initWatchdogRef.current) {
      clearTimeout(initWatchdogRef.current);
    }
    initWatchdogRef.current = setTimeout(() => {
      if (voiceClientRef.current && voiceClientRef.current.getState() === "connecting") {
        setErrorMessage("Voice session initialization timed out. Could not establish real-time voice channel within 12 seconds.");
        setRobotState("ERROR");
        setVoiceState("error");
        voiceClientRef.current.stop();
      }
    }, 12000);

    const sessionId = `customer_session_${Date.now()}`;
    setConversationSessionId(sessionId);
    setConversationStartedAt(new Date());
    const client = new VoiceClient({
      sessionId,
      accessToken: validToken,
      language: "en-US",
      voiceId: "matthew",
      echoGracePeriodMs: 300,
      bargeInRmsThreshold: 0.05,
      bargeInConsecutiveFrames: 2,
      onSessionStarted: (serverCustomerName) => {
        // A reconnected WebSocket cannot reuse an old verification challenge.
        setBookingChallenge(null);
        setBookingVerificationBusy(false);
        setBookingVerificationStatus("");
        if (bookingMuteRef.current !== null) {
          if (!bookingMuteRef.current) {
            voiceClientRef.current?.unmute();
            setIsMuted(false);
          }
          bookingMuteRef.current = null;
        }
        if (initWatchdogRef.current) {
          clearTimeout(initWatchdogRef.current);
          initWatchdogRef.current = null;
        }
        if (serverCustomerName) {
          setCustomerDisplayName(serverCustomerName);
        }
      },
      onDriverModeChange: (mode) => setDriverMode(mode),
      onPropertySelected: async (projectId, projectName) => {
        setSelectedPropertyIds((prev) => {
          const next = new Set(prev);
          next.add(projectId);
          return next;
        });
        const match = recommendedPropertiesRef.current.find((property) => getCanonicalProjectId(property) === projectId);
        if (match) {
          setPrimarySelectedProperty(match);
        } else if (projectName) {
          setPrimarySelectedProperty({ project_id: projectId, project_name: projectName });
        }
        try {
          const offersData = await api.customer.getPropertyOffers(projectId);
          setActiveOffers(offersData || []);
        } catch (e) {
          setActiveOffers([]);
        }
      },
      onStateChange: (state) => {
        setVoiceState(state);
        if (state === "connecting") {
          setRobotState("CONNECTING");
        } else if (state === "listening") {
          setRobotState("LISTENING");
        } else if (state === "offline_preview") {
          setRobotState("IDLE");
        } else if (state === "speaking") {
          setRobotState("SPEAKING");
        } else if (state === "thinking") {
          setRobotState("THINKING");
        } else if (state === "interrupted") {
          setRobotState("LISTENING");
        } else if (state === "completed") {
          setRobotState("DISCONNECTED");
        } else if (state === "error") {
          setRobotState("ERROR");
        } else if (state === "idle") {
          setRobotState("IDLE");
        }
      },
      onError: (err) => {
        if (initWatchdogRef.current) {
          clearTimeout(initWatchdogRef.current);
          initWatchdogRef.current = null;
        }
        setErrorMessage(err);
        setRobotState("ERROR");
        if (err.includes("1008") || err.toLowerCase().includes("authentication") || err.toLowerCase().includes("expired")) {
          clearStoredSession();
        }
      },
      onBookingVerification: (msg) => {
        if (msg.type === "booking_otp_required") {
          if (bookingMuteRef.current === null) {
            bookingMuteRef.current = voiceClientRef.current?.getIsMuted() ?? false;
          }
          voiceClientRef.current?.mute();
          setIsMuted(true);
          setBookingChallenge(msg);
          setBookingVerificationStatus("");
          setBookingVerificationBusy(false);
          setBookingNotice("");
        } else {
          setBookingVerificationBusy(false);
          if (msg.status === "invalid") {
            setBookingVerificationStatus(msg.message || "Invalid code.");
            return;
          }
          setBookingChallenge(null);
          setBookingNotice(msg.message || "");
          setBookingVerificationStatus("");
          if (bookingMuteRef.current === false) {
            voiceClientRef.current?.unmute();
            setIsMuted(false);
          }
          bookingMuteRef.current = null;
        }
      },
      onSiteVisitBooked: (booking) => {
        const raw = booking as any;
        const payload = { ...raw, ...(raw.data || {}) };

        if (!payload.visiting_id ||
            payload.saved === false ||
            payload.booking_confirmed === false) {
          return;
        }

        setSiteVisitBooking(booking);
        setRobotState("HAPPY");

        const alreadyAttached = transcriptsRef.current.some(
          message => message.richParts?.some(
            part => part.kind === "visitor_pass" &&
              part.booking.visiting_id === payload.visiting_id
          )
        );

        const alreadyQueued = pendingRichPartsRef.current.some(
          queued => queued.part.kind === "visitor_pass" &&
            queued.part.booking.visiting_id === payload.visiting_id
        );

        if (!alreadyAttached && !alreadyQueued) {
          attachOrQueueRichPart({
            kind: "visitor_pass",
            booking: payload,
          });
        }

        void loadMyPropertyVisits();
      },
      onPropertyLocation: (loc) => {
        if (loc && loc.project_id) setPropertyLocation(loc);
      },
      onToolStart: (_toolName) => {
        setRobotState("THINKING");
      },
      onToolComplete: (toolName, success, data, turnId) => {
        const isPropertySearchTool =
          toolName === "search_properties" ||
          ((toolName === "query_active_dataset" || toolName === "query_business_dataset") && data && !data.faq_found);
        if (isPropertySearchTool && data) {
          const isShowAll = data.show_all === true;
          const properties = isShowAll
            ? data.all_matches || data.properties || data.exact_matches || []
            : data.properties || data.exact_matches || data.records || [];
          const catalogue = normalizeActualProjectRecommendations(properties, isShowAll);
          recommendedPropertiesRef.current = catalogue;
          setRecommendedProperties(catalogue);
          setVisiblePropertyCount(9);
          setSelectedPropertyIds(catalogue.length ? new Set([catalogue[0].project_id]) : new Set());
          setPrimarySelectedProperty(catalogue[0] || null);
          setActiveGallery(null);
          setActiveOffers([]);
          if (catalogue[0]) {
            api.customer.getPropertyOffers(catalogue[0].project_id)
              .then((offers) => setActiveOffers(offers || []))
              .catch(() => setActiveOffers([]));
          }
          if (catalogue.length > 0) {
            attachOrQueueRichPart({ kind: "catalogue", properties: catalogue, showAll: isShowAll }, turnId);
          }
        }
        if ((toolName === "show_property_images" || toolName === "get_property_details") && data) {
          if (data.clarification_required && Array.isArray(data.properties)) {
            const candidateCatalogue = normalizeActualProjectRecommendations(data.properties, false);
            recommendedPropertiesRef.current = candidateCatalogue;
            setRecommendedProperties(candidateCatalogue);
            setVisiblePropertyCount(9);
            setSelectedPropertyIds(new Set());
            setPrimarySelectedProperty(null);
            setActiveGallery(null);
            setActiveOffers([]);
          }
          const gallery = (data.images?.length || data.has_images === false || data.unavailable_reason)
            ? data
            : (data.gallery?.images?.length || data.gallery?.has_images === false || data.gallery?.unavailable_reason)
              ? data.gallery
              : undefined;
          const projectId = getCanonicalProjectId(data) || getCanonicalProjectId(gallery);
          if (projectId) {
            setSelectedPropertyIds((prev) => {
              const next = new Set(prev);
              next.add(projectId);
              return next;
            });
          }
          const property = recommendedPropertiesRef.current.find((item) => item.project_id === projectId)
            || normalizeActualProjectRecommendations(data.properties || [data], true).find((item) => item.project_id === projectId)
            || (projectId ? { project_id: projectId, project_name: data.project_name || data.Project_Name || "Selected property" } : null);
          if (property) {
            setPrimarySelectedProperty(property);
            attachOrQueueRichPart({ kind: "property", property, gallery }, turnId);
          }
        }
        if ((toolName === "book_site_visit" || toolName === "reschedule_site_visit" || toolName === "cancel_site_visit") && success) {
          void loadMyPropertyVisits();
        }
        if (toolName === "get_property_location" && success && data && data.project_id) {
          setPropertyLocation(data);
        }
        const next = mapBackendEventToRobotState("tool_call_complete", {
          tool_name: toolName,
          success,
          data,
        });
        setRobotState(next);
      },
      onSessionWarning: (_message, remainingSeconds) => {
        setSessionWarning(`Conversation ending in ${remainingSeconds} seconds.`);
      },
      onSessionCompleted: (message) => {
        setSessionCompletedMessage(message || "Conversation completed. Thank you for speaking with our Real Estate AI Advisor.");
        setRobotState("DISCONNECTED");
        const finalized = transcriptsRef.current.map((entry) => (entry.isFinal ? entry : { ...entry, isFinal: true }));
        transcriptsRef.current = finalized;
        setTranscripts(finalized);
      },
      onTranscript: (role, delta, isFinal, turnId) => {
        if (role === "user" && isFinal) {
          // Keep queued catalogue/property results across fragmented user speech chunks;
          // only discard non-catalogue queued items from unrelated older turns.
          pendingRichPartsRef.current = pendingRichPartsRef.current.filter(
            (queued) =>
              queued.part.kind === "catalogue" ||
              queued.part.kind === "property" ||
              (turnId ? queued.turnId === turnId : false),
          );
        }
        let updated = updateLiveTranscript(transcriptsRef.current, role, delta, isFinal, new Date(), turnId);
        if (role === "assistant" && pendingRichPartsRef.current.length) {
          const currentTurn = updated[updated.length - 1];
          const resolvedTurnId = turnId || currentTurn?.turnId;
          const toAttach: Array<{ part: TranscriptRichPart; turnId?: string }> = [];
          const remaining: Array<{ part: TranscriptRichPart; turnId?: string }> = [];
          for (const queued of pendingRichPartsRef.current) {
            if (
              queued.part.kind === "catalogue" ||
              queued.part.kind === "property" ||
              !queued.turnId ||
              !resolvedTurnId ||
              queued.turnId === resolvedTurnId
            ) {
              toAttach.push(queued);
            } else {
              remaining.push(queued);
            }
          }
          for (const queued of toAttach) {
            updated = attachRichPartToAssistantTurn(updated, queued.part, currentTurn?.id, resolvedTurnId || queued.turnId);
          }
          pendingRichPartsRef.current = remaining;
        }
        transcriptsRef.current = updated;
        setTranscripts(updated);
      },
    });

    voiceClientRef.current = client;
    await client.start();
  };

  // Onboarding opens the voice page and attempts to start once.
  useEffect(() => {
    if (!autoStartRef.current && session?.role === "customer" && new URLSearchParams(window.location.search).get("start") === "1") {
      autoStartRef.current = true;
      window.history.replaceState(null, "", window.location.pathname);
      void handleStartSession();
    }
  }, [session?.accessToken]);

  const handleStopSession = () => {
    setBookingChallenge(null);
    setBookingVerificationBusy(false);
    bookingMuteRef.current = null;
    if (initWatchdogRef.current) {
      clearTimeout(initWatchdogRef.current);
      initWatchdogRef.current = null;
    }
    voiceClientRef.current?.stop();
    voiceClientRef.current = null;
    setVoiceState("idle");
    setRobotState("DISCONNECTED");
    setIsMuted(false);
    setMouthOpen(0);
    setAudioLevel(0);
    setConversationStarted(false);
    const finalized = transcriptsRef.current.map((entry) => (entry.isFinal ? entry : { ...entry, isFinal: true }));
    transcriptsRef.current = finalized;
    setTranscripts(finalized);
  };

  const handleInterrupt = () => {
    voiceClientRef.current?.interrupt();
    setRobotState("LISTENING");
  };

  const handleQuickPrompt = async (question: string) => {
    // Quick prompts reuse the existing voice client; never create a second socket.
    // Starting a session is deliberate; do not claim the mock microphone recognizes speech.
    if (!isSessionActive) {
      await handleStartSession();
    }
    voiceClientRef.current?.sendTextMessage(question);
  };

  const handleToggleMute = () => {
    if (voiceClientRef.current) {
      const muted = voiceClientRef.current.toggleMute();
      setIsMuted(muted);
    }
  };

  const robotConfig = ROBOT_STATE_CONFIGS[robotState] || ROBOT_STATE_CONFIGS.IDLE;
  const inactiveSessionLabel = Boolean(errorMessage) || voiceState === "error"
    ? "Connection Error"
    : robotState === "DISCONNECTED"
    ? "Session Ended"
    : "Ready to Start";
  const inactiveSessionDescription = robotState === "DISCONNECTED"
    ? "The conversation has ended. Start a new conversation whenever you are ready."
    : "Select Start Conversation when you are ready to speak with the AI advisor.";
  const visibleCatalogueProperties = recommendedProperties.slice(0, visiblePropertyCount);
  const hasRichTranscript = transcripts.length > 0;
  const isSessionActive = voiceState !== "idle" && voiceState !== "error" && voiceState !== "completed";

  return (
    <ProtectedRoute allowedRoles={["customer", "super_owner"]}>
      <div className="bm-estate-world bm-voice-page bm-voice-fit">
        {bookingNotice && (
          <div role="status" className="bm-voice-notice max-w-5xl mx-auto my-3 p-3 rounded-xl border bg-white text-slate-800">
            {bookingNotice}
          </div>
        )}
        {bookingChallenge && (
          <BookingVerification
            key={bookingChallenge.challenge_id}
            challenge={bookingChallenge}
            status={bookingVerificationStatus}
            busy={bookingVerificationBusy}
            onSubmit={(code) => {
              setBookingVerificationBusy(true);
              if (!voiceClientRef.current?.sendBookingVerification(bookingChallenge.challenge_id, code)) {
                setBookingVerificationBusy(false);
                setBookingVerificationStatus("Connection unavailable. Please reconnect and request the visit again.");
              }
            }}
            onCancel={() => {
              if (!voiceClientRef.current?.cancelBookingVerification(bookingChallenge.challenge_id)) {
                setBookingChallenge(null);
                setBookingVerificationBusy(false);
              }
            }}
          />
        )}
        <div className="bm-voice-shell">
        {/* Header */}
        <div className="bm-advisor-banner">
          <div className="bm-banner-layout">
            <div>
              <div className="bm-banner-eyebrow">
                <Sparkles className="w-5 h-5" />
                <span className="text-xs font-bold uppercase tracking-wider">Brainmagic Voice AI</span>
              </div>
              <h1 className="bm-banner-title">
                Real Estate Voice Advisor
              </h1>
              <p className="bm-banner-description">
                Speak directly with the AI advisor to search verified inventory, compare floor plans, and schedule site visits.
              </p>
            </div>

            {/* Display Mode & Language Controls */}
            <div className="bm-banner-controls">
              {/* Language Selector */}

              {!isSessionActive && (
                <span className="bm-mic-status bm-mic-status-off"><span className="bm-status-dot"/> Microphone Inactive</span>
              )}
              {/* Microphone status badge: strictly visible only during an active established conversation */}
              {conversationStarted && isSessionActive && (driverMode === "mock" || (driverMode === "nova_sonic" && ["listening", "thinking", "speaking"].includes(voiceState))) && (
                <div className="flex items-center space-x-2 text-xs font-medium px-3 py-1.5 rounded-full border border-sky-100 bg-white shadow-xs animate-in fade-in duration-200">
                  {driverMode === "mock" ? (
                    <>
                      <span className="w-2 h-2 rounded-full bg-amber-500"></span>
                      <span className="text-amber-800 font-semibold">Offline Preview</span>
                    </>
                  ) : isMuted ? (
                    <>
                      <span className="w-2 h-2 rounded-full bg-amber-500"></span>
                      <span className="text-amber-800 font-semibold">Microphone Muted</span>
                    </>
                  ) : (
                    <>
                      <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
                      <span className="text-slate-700 font-semibold">Microphone Active</span>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Error notification banner with actionable retry button */}
        {errorMessage && (
          <div className="mb-6 p-4 rounded-xl bg-red-50 border border-red-200 flex items-start space-x-3 text-red-800 text-sm animate-in fade-in">
            <AlertTriangle className="w-5 h-5 flex-shrink-0 mt-0.5 text-red-500" />
            <div className="flex-1 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <span className="font-semibold">Voice Connection Alert:</span> {errorMessage}
              </div>
              <button
                type="button"
                onClick={handleStartSession}
                className="self-start sm:self-auto inline-flex items-center space-x-1.5 px-3.5 py-1.5 rounded-lg bg-red-600 hover:bg-red-700 text-white font-semibold text-xs shadow-xs transition-colors whitespace-nowrap active:scale-95"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Retry Connection</span>
              </button>
            </div>
          </div>
        )}

        {/* Advance Session Expiry Warning */}
        {sessionWarning && isSessionActive && (
          <div className="mb-6 p-4 rounded-xl bg-amber-50 border border-amber-200 flex items-start space-x-3 text-amber-900 text-sm">
            <Clock className="w-5 h-5 flex-shrink-0 mt-0.5 text-amber-600" />
            <div className="flex-1">
              <span className="font-semibold">Session Notice:</span> {sessionWarning}
            </div>
          </div>
        )}

        {/* Session Completed Confirmation */}
        {sessionCompletedMessage && !isSessionActive && (
          <div className="mb-6 p-4 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start space-x-3 text-emerald-900 text-sm">
            <CheckCircle2 className="w-5 h-5 flex-shrink-0 mt-0.5 text-emerald-600" />
            <div className="flex-1">
              <span className="font-semibold">Conversation Completed:</span> {sessionCompletedMessage}
            </div>
          </div>
        )}

        {/* ONE Unified Main Conversation Container */}
        <div className="bm-conversation-panel" data-voice-mode={driverMode || "idle"}>
          <div className="bm-conversation-columns lg:grid-cols-12">
            {/* LEFT SECTION: Single Continuous Live Conversation Stream */}
            <div
              key="panel-live-conversation"
              className="bm-conversation-left lg:col-span-7 order-2 lg:order-1 flex flex-col pr-0 lg:pr-8 border-t lg:border-t-0 lg:border-r border-sky-100 pt-6 lg:pt-0 relative"
            >
                {/* Header */}
                <div className="flex items-center justify-between pb-3 border-b border-sky-50">
                  <div className="flex items-center space-x-2.5">
                    <div className="w-9 h-9 rounded-xl bg-sky-50 text-sky-700 border border-sky-100 flex items-center justify-center">
                      <MessageSquare className="w-4 h-4" />
                    </div>
                    <div>
                      <h2 className="bm-conversation-heading" aria-label="Voice Session">Live Conversation</h2>
                      <p className="bm-conversation-subtitle" title={driverMode === "nova_sonic" ? "Nova Sonic voice session" : undefined}>{driverMode === "mock" ? "Browser voice preview (offline)" : driverMode === "nova_sonic" ? "Real-time voice conversation" : "Real-time voice conversation"}</p>
                    </div>
                  </div>

                  <div className="flex items-center space-x-2">
                    {!isSessionActive && <span className="bm-live-stream-badge"><span className="bm-status-dot"/>{inactiveSessionLabel}</span>}
                    {(isSessionActive || voiceState === "completed" || voiceState === "error" || Boolean(errorMessage)) && (
                      <span className={`inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold border ${driverMode === "mock" || (isMuted && ["listening", "interrupted"].includes(voiceState)) ? "bg-amber-50 text-amber-800 border-amber-200" : "bg-emerald-50 text-emerald-700 border-emerald-200"}`}>
                        {Boolean(errorMessage) || voiceState === "error" ? "Error" : voiceState === "completed" ? "Ended" : voiceState === "connecting" || !driverMode ? "Connecting" : voiceState === "speaking" ? (driverMode === "mock" ? "Simulated Speaking" : "Speaking") : driverMode === "mock" ? "Offline Preview" : voiceState === "thinking" ? "Thinking" : isMuted ? "Microphone Muted" : (voiceState === "listening" || voiceState === "interrupted") ? "Listening" : "Connecting"}
                      </span>
                    )}
                    {transcripts.length > 0 && !isSessionActive && (
                      <button
                        type="button"
                        onClick={() => void downloadConversationPdf()}
                        className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-sky-700 hover:bg-sky-50"
                      >
                        <Download className="h-3.5 w-3.5" aria-hidden="true" />
                        Download full conversation PDF
                      </button>
                    )}
                    {conversationPdfError && (
                      <span role="alert" className="text-xs text-rose-700">{conversationPdfError}</span>
                    )}
                    {transcripts.length > 0 && !isSessionActive && (
                      <button
                        type="button"
                        onClick={() => {
                          transcriptsRef.current = [];
                          pendingRichPartsRef.current = [];
                          setTranscripts([]);
                        }}
                        className="text-slate-400 hover:text-slate-600 p-1.5 rounded-lg hover:bg-slate-50 transition-colors"
                        title="Clear transcript history"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
                {isSessionActive && driverMode === "mock" && (
                  <p className="mt-2 text-xs text-amber-800" role="status">
                    Browser voice preview. Offline microphone recognition is unavailable; spoken input is not transcribed.
                  </p>
                )}

                {/* Single Continuous Conversation Stream */}
                <div className="relative mt-3 bm-voice-stream-layout">
                  <div
                    ref={transcriptScrollRef}
                    onScroll={(e) => {
                      const target = e.currentTarget;
                      const isAtBottom = target.scrollHeight - target.scrollTop - target.clientHeight < 40;
                      setUserScrolledUp(!isAtBottom);
                    }}
                    className={`${hasRichTranscript ? "h-[min(70vh,650px)] min-h-[440px]" : "bm-voice-stream-empty"} bm-voice-stream overflow-y-auto py-3 px-3 space-y-2 rounded-2xl`}
                  >
                    {!hasRichTranscript ? (
                      <div className="bm-listening-stage" role="status">
                        <div className="bm-audio-wave" aria-hidden="true">
                          {Array.from({length: 19}, (_, i) => <span key={i} style={{height: `${13 + (i % 5) * 10 + (i > 6 && i < 13 ? 12 : 0)}px`}}/>)}
                        </div>
                        <button type="button" className="bm-main-microphone" aria-label={isSessionActive ? "Voice conversation active" : "Start voice conversation"} disabled={isSessionActive} onClick={handleStartSession}>
                          <Mic size={64} strokeWidth={1.8} aria-hidden="true" />
                        </button>
                        <div className="bm-audio-wave bm-audio-wave-right" aria-hidden="true">
                          {Array.from({length: 19}, (_, i) => <span key={i} style={{height: `${13 + ((i + 1) % 5) * 10 + (i > 6 && i < 13 ? 12 : 0)}px`}}/>)}
                        </div>
                        <span className={`bm-listening-badge ${driverMode === "nova_sonic" && isSessionActive && !isMuted ? "bm-badge-live" : ""}`}>
                          <span className="bm-status-dot" />
                          {driverMode === "mock"
                            ? "Offline Preview"
                            : !isSessionActive
                              ? "Microphone Inactive"
                              : isMuted
                                ? "Microphone Muted"
                                : voiceState === "connecting"
                                  ? "Connecting"
                                  : voiceState === "speaking"
                                    ? "Advisor Speaking"
                                    : voiceState === "thinking"
                                      ? "Searching Inventory"
                                      : "Microphone Active"}
                        </span>
                        <h3>{driverMode === "mock" && isSessionActive ? "Offline Voice Preview" : voiceState === "connecting" ? "Connecting to Voice AI" : voiceState === "speaking" ? driverMode === "mock" ? "Simulated Speaking" : "Advisor is Speaking" : voiceState === "thinking" ? "Processing Your Request" : (voiceState === "listening" || voiceState === "interrupted") && isMuted ? "Microphone Muted" : voiceState === "listening" ? "I’m Listening — Go Ahead and Speak" : !isSessionActive ? inactiveSessionLabel : "Preparing Voice Session"}</h3>
                        <p>{driverMode === "mock" && isSessionActive ? "Offline microphone recognition is unavailable; spoken input is not transcribed." : voiceState === "connecting" ? "Establishing the voice session. The advisor will greet you shortly." : voiceState === "speaking" && driverMode === "mock" ? "The mock driver is simulating the advisor response; no real speech is being generated." : voiceState === "speaking" ? (isMuted ? "Listen to the response. Unmute your microphone when you are ready to speak." : "Listen to the response or speak anytime to interrupt.") : voiceState === "thinking" ? "Searching verified inventory for your request." : (voiceState === "listening" || voiceState === "interrupted") && isMuted ? "Unmute the microphone when you are ready to speak." : voiceState === "listening" ? "Say “Hello” or ask about available 2BHK, 3BHK, luxury villas, or budget options." : !isSessionActive ? inactiveSessionDescription : "Preparing the voice session."}</p>
                      </div>
                    ) : (
                      transcripts.map((entry) => {
                        const isRobot = entry.role === "assistant";
                        return (
                          <div
                            key={entry.id}
                            className={`bm-transcript-entry flex w-full min-w-0 ${isRobot ? "justify-start" : "justify-end"}`}
                            data-rich-entry={Boolean(entry.richParts?.length)}
                          >
                            <div
                              className={`w-fit min-w-0 ${isRobot && entry.richParts?.length ? "w-full max-w-full" : "max-w-[92%] sm:max-w-[86%]"} rounded-2xl border px-3 py-2 shadow-sm transition-all animate-in fade-in duration-200 ${
                                isRobot
                                  ? "bg-white border-slate-200 text-slate-900 rounded-tl-md"
                                  : "bg-sky-100 border-sky-200 text-slate-900 rounded-tr-md"
                              }`}
                            >
                              {/* Speaker Label (Uppercase) & Timestamp */}
                              <div className="bm-transcript-header flex items-center space-x-2">
                                {isRobot ? (
                                  <>
                                    <div className="w-5 h-5 rounded-md bg-sky-600 text-white flex items-center justify-center shadow-xs">
                                      <Bot className="w-3 h-3" />
                                    </div>
                                    <span className="text-xs font-bold text-sky-800 tracking-wider">ROBOT</span>
                                  </>
                                ) : (
                                  <>
                                    <div className="w-5 h-5 rounded-md bg-sky-600 text-white flex items-center justify-center shadow-xs">
                                      <User className="w-3 h-3" />
                                    </div>
                                    <span className="text-xs font-bold text-sky-800 tracking-wider">CUSTOMER</span>
                                  </>
                                )}
                                <span className="text-[10px] text-slate-400 font-normal">{entry.timestamp}</span>
                              </div>

                              {/* Message Content */}
                              <div className={`text-sm text-slate-800 leading-relaxed mt-1.5 min-w-0 ${isRobot && entry.richParts?.length ? "" : "pl-7"}`}>
                                <p className="bm-transcript-plain whitespace-pre-wrap break-words [overflow-wrap:anywhere] font-normal pl-0">
                                  {formatTranscriptText(entry.text, entry.isFinal)}
                                  {!entry.isFinal && (
                                    <span
                                      className={`inline-block w-1.5 h-3.5 ml-1.5 rounded-full align-middle animate-pulse ${
                                        isRobot ? "bg-sky-500" : "bg-emerald-500"
                                      }`}
                                    />
                                  )}
                                </p>
                                {isRobot && entry.richParts?.map((part, partIndex) => (
                                  <div key={`${entry.id}-rich-${partIndex}`} className="mt-3 border-t border-slate-100 pt-3">
                                    {part.kind === "visitor_pass" ? (
                                      <div data-inline-visitor-pass="true">
                                        {(() => {
                                          const savedVisit = myPropertyVisits.find(
                                            visit => visit.visiting_id === part.booking.visiting_id
                                          );

                                          return savedVisit ? (
                                            <VisitorPass booking={savedVisit} />
                                          ) : (
                                            <div className="rounded-xl border border-blue-200 bg-blue-50 p-4 text-sm text-slate-700">
                                              <p className="font-bold">Visiting ID: {part.booking.visiting_id}</p>
                                              <p className="mt-2">Loading your saved appointment details.</p>
                                              <button
                                                type="button"
                                                onClick={() => void loadMyPropertyVisits()}
                                                className="mt-2 font-semibold text-blue-700 underline"
                                              >
                                                Refresh Visitor Pass
                                              </button>
                                            </div>
                                          );
                                        })()}
                                      </div>
                                    ) : part.kind === "catalogue" ? (
                                      <div data-inline-catalogue="true">
                                        {part.properties.some((property: CatalogueProperty) => property.is_demo_preview) && (
                                          <p className="mb-3 text-xs text-amber-800">Unverified preview listings; availability is not confirmed.</p>
                                        )}
                                          <div className="grid grid-cols-1 gap-5">
                                            {part.properties.slice(0, inlineVisibleCounts[entry.id] ?? 3).map((property: CatalogueProperty) => {
                                              const projectId = property.project_id;
                                              const cardKey = `${entry.id}-${projectId}`;
                                              const isExpanded = Boolean(expandedPropertyDetails[cardKey]);
                                              const exactPrice = formatExactInrPrice(property);
                                              const areaText = Number(property.area_sqft) > 0
                                                ? `${Number(property.area_sqft).toLocaleString("en-IN")} sq.ft.`
                                                : property.area_sqft;
                                              const isValidField = (val: unknown) =>
                                                val !== undefined &&
                                                val !== null &&
                                                String(val).trim() !== "" &&
                                                !["n/a", "na", "not applicable"].includes(String(val).trim().toLowerCase());
                                              return (
                                                <article key={cardKey} data-project-id={projectId} className="group overflow-hidden rounded-2xl border border-sky-200/80 bg-white shadow-sm transition hover:shadow-md">
                                                  <div
                                                    role="button"
                                                    tabIndex={0}
                                                    className="relative aspect-[16/9] w-full cursor-pointer overflow-hidden bg-slate-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-600"
                                                    aria-label={`Open photos for ${property.project_name}`}
                                                    onClick={async () => {
                                                      await handleSelectRecommendedProperty(property, false);
                                                      const response = await api.customer.getPropertyImages(projectId).catch(() => undefined);
                                                      const gallery = response?.project_id === projectId ? response : undefined;
                                                      const updated = transcriptsRef.current.map((message) => message.id !== entry.id ? message : {
                                                        ...message,
                                                        richParts: (message.richParts || []).map((candidate, candidateIndex) => candidateIndex === partIndex
                                                          ? { kind: "property" as const, property, gallery, returnProperties: part.properties, showAll: part.showAll }
                                                          : candidate),
                                                      });
                                                      transcriptsRef.current = updated;
                                                      setTranscripts(updated);
                                                    }}
                                                    onKeyDown={(e) => {
                                                      if (e.key === "Enter" || e.key === " ") {
                                                        e.preventDefault();
                                                        e.currentTarget.click();
                                                      }
                                                    }}
                                                  >
                                                    <PropertyCatalogueImage property={property} />
                                                    <span className="absolute top-3 left-3 rounded-md bg-slate-900/75 px-2.5 py-1 text-[11px] font-semibold text-white backdrop-blur-sm">
                                                      Front Elevation
                                                    </span>
                                                    {property.is_updated_catalog === true && (
                                                      <span className="absolute bottom-3 left-3 rounded-md bg-black/70 px-2 py-0.5 text-[10px] font-medium text-white">
                                                        Reference Photograph
                                                      </span>
                                                    )}
                                                  </div>

                                                  <div className="space-y-3 p-4 sm:p-5 text-left">
                                                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                                                      <h3 className="min-w-0 whitespace-normal break-words text-base sm:text-lg font-bold leading-snug text-slate-950">
                                                        {property.project_name}
                                                      </h3>
                                                      <span className="shrink-0 text-base sm:text-lg font-bold text-sky-700">
                                                        {exactPrice || property.featured_bhk_price_note || "Price on request"}
                                                      </span>
                                                    </div>

                                                    {(property.locality || property.city || property.state) && (
                                                      <p className="flex items-center gap-1.5 text-sm font-medium text-slate-600">
                                                        <MapPin className="h-3.5 w-3.5 shrink-0 text-sky-600" />
                                                        <span>{[property.locality, property.city, property.state].filter(Boolean).join(", ")}</span>
                                                      </p>
                                                    )}

                                                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-700">
                                                      {(property.project_type || property.property_category) && (
                                                        <span className="rounded-md bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                                                          {property.project_type || property.property_category}
                                                        </span>
                                                      )}
                                                      {(property.featured_bhk || property.configuration) && (
                                                        <span className="rounded-md bg-sky-50 px-2.5 py-1 font-semibold text-sky-800">
                                                          {property.featured_bhk || property.configuration}
                                                        </span>
                                                      )}
                                                      {isValidField(areaText) && (
                                                        <span className="rounded-md bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                                                          {String(areaText)}
                                                        </span>
                                                      )}
                                                      {isValidField(property.floor_number) && (
                                                        <span className="rounded-md bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                                                          Floor {property.floor_number}
                                                        </span>
                                                      )}
                                                      {property.property_status && (
                                                        <span className="rounded-md bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                                                          {property.property_status}
                                                        </span>
                                                      )}
                                                      {property.availability_status === "Yes" && Number(property.available_units) > 0 && (
                                                        <span className="rounded-md bg-emerald-50 px-2.5 py-1 font-semibold text-emerald-700">
                                                          {property.available_units} {Number(property.available_units) === 1 ? "unit" : "units"} available
                                                        </span>
                                                      )}
                                                      {isValidField(property.price_negotiable) && (
                                                        <span className="rounded-md bg-sky-50 px-2.5 py-1 font-medium text-sky-700">
                                                          {String(property.price_negotiable).toLowerCase() === "no" ? "Fixed price" : "Negotiable"}
                                                        </span>
                                                      )}
                                                    </div>

                                                    {property.verified_amenities && (
                                                      <p className="line-clamp-1 text-xs text-slate-600">
                                                        <span className="font-semibold text-slate-700">Amenities:</span> {property.verified_amenities}
                                                      </p>
                                                    )}
                                                    {Array.isArray(property.nearby_facilities) && property.nearby_facilities.length > 0 && (
                                                      <p className="line-clamp-1 text-xs text-slate-600">
                                                        <span className="font-semibold text-slate-700">Nearby:</span>{" "}
                                                        {property.nearby_facilities
                                                          .map((f: any) =>
                                                            `${f.type || f.name}${typeof f.distance_km === "number" ? ` (${f.distance_km} km)` : " (Illustrative)"}`
                                                          )
                                                          .join(", ")}
                                                      </p>
                                                    )}

                                                    <div className="flex flex-wrap items-center gap-2.5 pt-1">
                                                      <button
                                                        type="button"
                                                        className="rounded-lg border border-sky-200 bg-sky-50 px-4 py-2 text-xs font-semibold text-sky-800 transition hover:bg-sky-100"
                                                        onClick={async () => {
                                                          await handleSelectRecommendedProperty(property, false);
                                                          setExpandedPropertyDetails((prev) => ({ ...prev, [cardKey]: !prev[cardKey] }));
                                                        }}
                                                      >
                                                        {isExpanded ? "Hide Details" : "View Details"}
                                                      </button>
                                                      <button
                                                        type="button"
                                                        className="rounded-lg bg-sky-600 px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-sky-700"
                                                        onClick={async () => {
                                                          await handleSelectRecommendedProperty(property, false);
                                                          voiceClientRef.current?.sendTextMessage(`I would like to book a site visit for ${property.project_name}`);
                                                        }}
                                                      >
                                                        Book a Site Visit
                                                      </button>
                                                    </div>

                                                    {isExpanded && (
                                                      <div className="mt-3 space-y-2.5 rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 text-xs">
                                                        {property.full_address && (
                                                          <p className="text-slate-700">
                                                            <span className="font-semibold text-slate-900">Address:</span> {property.full_address}
                                                          </p>
                                                        )}
                                                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                                                          {[
                                                            ["Unit number", property.unit_number],
                                                            ["Total floors", property.floor_count],
                                                            ["Bedrooms", property.bedrooms],
                                                            ["Bathrooms", property.bathrooms],
                                                            ["Balconies", property.balcony_count],
                                                            ["Lift", property.lift_available],
                                                            ["Parking spaces", property.parking_spaces],
                                                            ["Furnishing", property.furnishing],
                                                            ["Facing", property.facing],
                                                          ].filter(([, value]) => isValidField(value)).map(([label, value]) => (
                                                            <div key={String(label)} className="min-w-0">
                                                              <p className="text-[10px] text-slate-500">{label}</p>
                                                              <p className="break-words font-semibold text-slate-800">{String(value)}</p>
                                                            </div>
                                                          ))}
                                                        </div>
                                                        {property.verified_key_features && (
                                                          <p className="leading-relaxed text-slate-700">
                                                            <span className="font-semibold text-slate-900">Specifications:</span> {property.verified_key_features}
                                                          </p>
                                                        )}
                                                        {property.verified_amenities && (
                                                          <p className="leading-relaxed text-slate-700">
                                                            <span className="font-semibold text-slate-900">All Amenities:</span> {property.verified_amenities}
                                                          </p>
                                                        )}
                                                        {Array.isArray(property.nearby_facilities) && property.nearby_facilities.length > 0 && (
                                                          <p className="leading-relaxed text-slate-700">
                                                            <span className="font-semibold text-slate-900">Nearby Facilities:</span>{" "}
                                                            {property.nearby_facilities
                                                              .map((f: any) =>
                                                                `${f.name} [${f.type}]${typeof f.distance_km === "number" ? ` - ${f.distance_km} km` : " - Illustrative (distance unverified)"}`
                                                              )
                                                              .join("; ")}
                                                          </p>
                                                        )}
                                                        {property.offer_details && !String(property.offer_details).toLowerCase().includes("no special price offer") && (
                                                          <p className="font-medium text-emerald-700">
                                                            <span className="font-semibold">Offers:</span> {property.offer_details}
                                                          </p>
                                                        )}
                                                        {property.official_url && /^https?:\/\//i.test(String(property.official_url)) && (
                                                          <div>
                                                            <a
                                                              href={String(property.official_url)}
                                                              target="_blank"
                                                              rel="noopener noreferrer"
                                                              className="inline-flex items-center font-medium text-sky-700 underline hover:text-sky-900"
                                                            >
                                                              Official project page
                                                            </a>
                                                          </div>
                                                        )}
                                                      </div>
                                                    )}
                                                  </div>
                                                </article>
                                              );
                                            })}
                                            {part.properties.length > (inlineVisibleCounts[entry.id] ?? 3) && (
                                              <button
                                                type="button"
                                                className="w-full rounded-xl border border-sky-200 bg-white px-4 py-2.5 text-xs font-semibold text-sky-800 shadow-sm transition hover:bg-sky-50"
                                                onClick={() => setInlineVisibleCounts((previous) => ({ ...previous, [entry.id]: Math.min((previous[entry.id] ?? 3) + 3, part.properties.length) }))}
                                              >
                                                Load more properties ({part.properties.length - (inlineVisibleCounts[entry.id] ?? 3)} more)
                                              </button>
                                            )}
                                          </div>
                                      </div>
                                    ) : (
                                      <div className="space-y-3" data-inline-property="true" data-project-id={part.property.project_id}>
                                        <button type="button" className="rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50" onClick={() => {
                                          const updated = transcriptsRef.current.map((message) => message.id !== entry.id ? message : {
                                            ...message,
                                            richParts: (message.richParts || []).map((candidate, candidateIndex) => candidateIndex === partIndex
                                              ? { kind: "catalogue" as const, properties: part.returnProperties || [part.property], showAll: Boolean(part.showAll) }
                                              : candidate),
                                          });
                                          transcriptsRef.current = updated;
                                          setTranscripts(updated);
                                        }}>Back to properties</button>
                                        {part.gallery?.project_id === part.property.project_id && part.gallery?.images?.some((image: any) => image.project_id === part.property.project_id && isVerifiedOfficialImageSet(image))
                                          ? <PropertyImageGallery gallery={part.gallery} onClose={() => {
                                              const updated = transcriptsRef.current.map((message) => message.id !== entry.id ? message : {
                                                ...message,
                                                richParts: (message.richParts || []).map((candidate, candidateIndex) => candidateIndex === partIndex
                                                  ? { kind: "catalogue" as const, properties: part.returnProperties || [part.property], showAll: Boolean(part.showAll) }
                                                  : candidate),
                                              });
                                              transcriptsRef.current = updated;
                                              setTranscripts(updated);
                                            }} />
                                          : <p className="py-2 text-xs text-slate-500">{part.gallery?.unavailable_reason || "No matching property images are available."}</p>}
                                      </div>
                                    )}
                                  </div>
                                ))}
                              </div>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>

                  {/* Floating "Latest messages" button when customer scrolled up */}
                  {userScrolledUp && (
                    <button
                      type="button"
                      onClick={() => {
                        setUserScrolledUp(false);
                        if (transcriptScrollRef.current) {
                          transcriptScrollRef.current.scrollTo({
                            top: transcriptScrollRef.current.scrollHeight,
                            behavior: "smooth",
                          });
                        }
                      }}
                      className="absolute bottom-4 right-4 bg-slate-900 text-white text-xs font-semibold px-3 py-1.5 rounded-full shadow-lg flex items-center space-x-1.5 hover:bg-slate-800 transition-all z-10"
                    >
                      <ArrowDown className="w-3.5 h-3.5" />
                      <span>Latest messages</span>
                    </button>
                  )}
                  {/* Bottom listening/microphone bar during active sessions */}
                  {isSessionActive && transcripts.length > 0 && (
                    <div className="mt-3 px-4 py-2.5 rounded-xl bg-sky-50/80 border border-sky-100 flex items-center justify-between text-xs bm-voice-listen-bar">
                      <div className="flex items-center space-x-2.5">
                        <span className={`w-2 h-2 rounded-full ${isMuted ? "bg-amber-500" : voiceState === "speaking" ? "bg-sky-500 animate-pulse" : "bg-emerald-500 animate-pulse"}`} />
                        <span className="font-semibold text-slate-700">
                          {isMuted ? "Microphone Muted" : voiceState === "speaking" ? "Advisor Speaking..." : voiceState === "thinking" ? "Searching Inventory..." : "Listening — Speak Anytime"}
                        </span>
                      </div>
                      <div className="flex items-center space-x-1 h-4" aria-hidden="true">
                        {[0.5, 0.9, 0.7, 1.0, 0.6].map((mult, idx) => (
                          <span
                            key={idx}
                            className="w-1 rounded-full bg-sky-500 transition-all duration-150"
                            style={{
                              height: `${Math.max(4, Math.round((isMuted ? 0.1 : Math.max(0.25, audioLevel)) * 16 * mult))}px`,
                            }}
                          />
                        ))}
                      </div>
                    </div>
                  )}
                </div>
                <div className="bm-quick-actions" aria-label="Suggested property questions">
                  <button type="button" onClick={() => handleQuickPrompt("Show available 2BHK options") }><Building2 size={22} />Show 2BHK options</button>
                  <button type="button" onClick={() => handleQuickPrompt("Compare the available floor plans") }><Layers3 size={22} />Compare floor plans</button>
                  <button type="button" onClick={() => handleQuickPrompt("Help me request a site visit") }><Calendar size={22} />Book a site visit</button>
                </div>
            </div>

            {/* RIGHT SECTION: 3D Robot Avatar */}
            <div
              key="panel-robot-avatar"
              className="bm-robot-column lg:col-span-5 order-1 lg:order-2 pl-0 lg:pl-4 w-full"
            >
              {/* 3D Animated Humanoid Robot Voice Avatar */}
              <div className="flex flex-col items-center justify-center">
                <div className="bm-robot-stage relative flex items-center justify-center p-2">
                  <img className="bm-reference-robot-accent" src="/design/robot-reference-art.png" alt="" aria-hidden="true" />
                  {/* Soft Sky-Blue Glow behind 3D Robot */}
                  <div
                    className="absolute w-60 h-60 rounded-full blur-3xl opacity-40 transition-all duration-700 pointer-events-none bg-sky-400"
                    style={{
                      transform: `scale(${1.0 + audioLevel * 0.9})`,
                    }}
                  />

                  <RobotAvatar3D
                    key="customer-robot-avatar"
                    state={robotState}
                    mouthOpen={mouthOpen}
                    mouthWidth={mouthWidth}
                    audioLevel={audioLevel}
                    className="w-72 h-72 sm:w-80 sm:h-80 z-10"
                    onClick={!isSessionActive ? handleStartSession : undefined}
                  />
                </div>

                {/* Status Badge */}
                <div className="mt-3">
                  <span
                    className="bm-robot-state-badge inline-flex items-center px-4 py-1.5 rounded-full text-xs font-bold uppercase tracking-wider text-white shadow-xs transition-colors"
                    style={{ backgroundColor: robotConfig.primaryColor }}
                  >
                    <span className={`w-2 h-2 rounded-full bg-white mr-2 ${isSessionActive ? "animate-ping" : ""}`} />
                    {isSessionActive && driverMode === "mock" ? "Offline Preview" : isSessionActive && robotState === "DISCONNECTED" ? "Session Active" : robotConfig.statusLabel}
                  </span>
                </div>
              </div>

              {/* Action Control Buttons */}
              <div className="bm-voice-action-controls mt-6 flex flex-wrap justify-center items-center gap-3">
                {!isSessionActive ? (
                  <button
                    type="button"
                    onClick={handleStartSession}
                    className={`inline-flex items-center space-x-2.5 rounded-full font-bold text-white bg-sky-600 hover:bg-sky-700 shadow-xl shadow-sky-600/25 transition-all transform hover:-translate-y-0.5 active:scale-95 ${
                      !conversationStarted ? "px-8 py-3.5 text-base" : "px-7 py-3 text-sm"
                    }`}
                  >
                    {robotState === "ERROR" ? (
                      <>
                        <RefreshCw className="w-5 h-5 text-sky-100" />
                        <span>Retry Connection</span>
                      </>
                    ) : conversationStarted ? (
                      <>
                        <Sparkles className="w-5 h-5 text-sky-100" />
                        <span>Start New Conversation</span>
                      </>
                    ) : (
                      <>
                        <Mic className="w-5 h-5 animate-pulse" />
                        <span>Start Conversation</span>
                      </>
                    )}
                  </button>
                ) : (
                  <>
                    {/* Mute Toggle */}
                    <button
                      type="button"
                      onClick={handleToggleMute}
                      className={`inline-flex items-center space-x-2 px-4 py-2.5 rounded-full text-sm font-semibold border transition-colors ${
                        isMuted
                          ? "bg-amber-50 hover:bg-amber-100 text-amber-800 border-amber-300"
                          : "bg-slate-100 hover:bg-slate-200 text-slate-700 border-slate-300"
                      }`}
                      title={isMuted ? "Unmute microphone" : "Mute microphone"}
                    >
                      {isMuted ? <MicOff className="w-4 h-4 text-amber-600" /> : <Mic className="w-4 h-4 text-slate-600" />}
                      <span>{isMuted ? "Unmute" : "Mute"}</span>
                    </button>

                    {/* Speech Interruption Control */}
                    <button
                      type="button"
                      onClick={handleInterrupt}
                      disabled={voiceState !== "speaking"}
                      className="inline-flex items-center space-x-2 px-4 py-2.5 rounded-full text-sm font-semibold text-sky-700 bg-sky-50 hover:bg-sky-100 border border-sky-300 transition-colors disabled:opacity-40"
                      title="Interrupt the AI while it is speaking"
                    >
                      <Radio className="w-4 h-4" />
                      <span>Interrupt</span>
                    </button>

                    {/* End Session */}
                    <button
                      type="button"
                      onClick={handleStopSession}
                      className="inline-flex items-center space-x-2 px-4 py-2.5 rounded-full text-sm font-semibold text-white bg-rose-600 hover:bg-rose-700 shadow-md shadow-rose-600/25 transition-colors"
                      title="End current voice conversation"
                    >
                      <PhoneOff className="w-4 h-4" />
                      <span>End</span>
                    </button>
                  </>
                )}
              </div>

              <div className="mt-4 flex items-center justify-center space-x-2 text-xs text-slate-500">
                <Info className="w-4 h-4 text-slate-400" />
                <span>Speak naturally.</span>
              </div>

              {/* Helpful Conversation Suggestions for Initial View */}
              {!conversationStarted && (
                <div className="bm-legacy-suggestions mt-6 pt-5 border-t border-sky-100 text-left w-full">
                  <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider text-center mb-3">
                    Sample Inquiries
                  </p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-slate-600">
                    <div className="p-2.5 rounded-xl bg-sky-50/50 border border-sky-100 italic">
                      &ldquo;Show me 2BHK flats under 80 Lakhs in Whitefield&rdquo;
                    </div>
                    <div className="p-2.5 rounded-xl bg-sky-50/50 border border-sky-100 italic">
                      &ldquo;Compare 3BHK villas near Sarjapur Road&rdquo;
                    </div>
                    <div className="p-2.5 rounded-xl bg-sky-50/50 border border-sky-100 italic sm:col-span-2 text-center">
                      &ldquo;Can you schedule a physical site visit for this Saturday?&rdquo;
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Dynamic Property Location Card (shown only when customer requests location/directions) */}
        {propertyLocation && (
          <div className="mt-6 max-w-6xl mx-auto bg-slate-900/95 border border-blue-500/40 rounded-3xl p-6 shadow-2xl backdrop-blur-xl animate-in fade-in slide-in-from-bottom-3">
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <div className="h-10 w-10 rounded-xl bg-blue-500/20 text-blue-300 border border-blue-500/30 flex items-center justify-center flex-shrink-0">
                  <MapPin className="w-5 h-5" />
                </div>
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-wider text-blue-300">
                    Property Location ({propertyLocation.project_id})
                  </span>
                  <h3 className="text-lg font-bold text-white mt-0.5">{propertyLocation.project_name}</h3>
                  <p className="text-sm text-slate-200 mt-1">
                    {propertyLocation.full_address || "Full street address is not recorded."}
                  </p>
                  <p className="text-xs text-slate-400 mt-1">
                    {[propertyLocation.locality, propertyLocation.city, propertyLocation.state, propertyLocation.pincode].filter(Boolean).join(", ")}
                  </p>
                  {!propertyLocation.address_precision_sufficient && (
                    <p className="text-xs text-amber-300 mt-2">
                      Recorded address precision is limited; exact turn-by-turn map navigation is unavailable.
                    </p>
                  )}
                  {propertyLocation.nearby_facilities_note && (
                    <p className="text-xs text-slate-400 mt-2">{propertyLocation.nearby_facilities_note}</p>
                  )}
                </div>
              </div>
              <div className="flex items-center gap-2 flex-shrink-0">
                {propertyLocation.address_precision_sufficient && propertyLocation.google_maps_url && (
                  <a
                    href={propertyLocation.google_maps_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold transition-colors"
                  >
                    <MapPin className="w-3.5 h-3.5" />
                    Open in Google Maps
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => setPropertyLocation(null)}
                  className="text-xs text-slate-400 hover:text-white px-2.5 py-1.5 rounded-lg hover:bg-slate-800 transition-colors"
                >
                  Dismiss
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Dynamic Site Visit Booking Confirmation Card */}
        {siteVisitBooking && (
          <div className="mt-6 max-w-6xl mx-auto bg-gradient-to-r from-emerald-950/80 to-slate-900 border-2 border-emerald-500/50 rounded-3xl p-6 sm:p-8 shadow-2xl backdrop-blur-xl animate-in fade-in slide-in-from-bottom-3">
            <div className="flex items-start space-x-4">
              <div className="h-12 w-12 rounded-2xl bg-emerald-500 text-white flex items-center justify-center flex-shrink-0 shadow-lg shadow-emerald-500/30">
                <CheckCircle2 className="w-7 h-7" />
              </div>
              <div className="flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-xl font-bold text-white flex items-center gap-2">
                    Site Visit Confirmed!
                    {(siteVisitBooking.visiting_id || siteVisitBooking.data?.visiting_id || siteVisitBooking.booking_reference) && (
                      <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                        Visiting ID: {siteVisitBooking.visiting_id || siteVisitBooking.data?.visiting_id || siteVisitBooking.booking_reference}
                      </span>
                    )}
                  </h3>
                  <button
                    onClick={() => setSiteVisitBooking(null)}
                    className="text-xs text-slate-400 hover:text-white px-2.5 py-1 rounded-lg hover:bg-slate-800 transition-colors"
                  >
                    Dismiss
                  </button>
                </div>
                <p className="mt-1 text-sm text-slate-300">
                  Your appointment has been registered in our real-time database and assigned to a property advisor.
                </p>
                <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs text-slate-200">
                  <div className="bg-slate-800/80 p-3 rounded-xl border border-slate-700/60">
                    <span className="text-slate-400 block text-[11px]">Property</span>
                    <span className="font-bold text-white text-sm">
                      {siteVisitBooking.property_name || siteVisitBooking.data?.property_name || "Verified Property"}
                    </span>
                    {(siteVisitBooking.city || siteVisitBooking.data?.city) && (
                      <span className="text-slate-400 block text-[11px] mt-0.5">
                        {siteVisitBooking.city || siteVisitBooking.data?.city}
                      </span>
                    )}
                  </div>
                  <div className="bg-slate-800/80 p-3 rounded-xl border border-slate-700/60">
                    <span className="text-slate-400 block text-[11px]">Appointment Date</span>
                    <span className="font-semibold text-emerald-300 text-sm">
                      {siteVisitBooking.formatted_date || siteVisitBooking.data?.formatted_date || siteVisitBooking.visit_date || "Confirmed Date"}
                    </span>
                  </div>
                  <div className="bg-slate-800/80 p-3 rounded-xl border border-slate-700/60">
                    <span className="text-slate-400 block text-[11px]">Time Slot</span>
                    <span className="font-semibold text-white text-sm">
                      {siteVisitBooking.visit_time || siteVisitBooking.data?.visit_time || "10:00 AM - 11:00 AM"}
                    </span>
                  </div>
                  <div className="bg-slate-800/80 p-3 rounded-xl border border-slate-700/60">
                    <span className="text-slate-400 block text-[11px]">Assigned Advisor</span>
                    <span className="font-medium text-slate-300">
                      {siteVisitBooking.assigned_agent || siteVisitBooking.data?.assigned_agent || "Senior Property Advisor"}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* My Property Visits (Authoritative Database Records) */}
        <div className="mt-6 max-w-6xl mx-auto bg-white/95 backdrop-blur-md border border-slate-200 rounded-3xl p-6 shadow-xl">
          <div className="flex items-center justify-between gap-3 mb-4 pb-3 border-b border-slate-100">
            <div>
              <h3 className="text-lg font-bold text-slate-900">My Property Visits</h3>
              <p className="text-xs text-slate-500">Your confirmed, rescheduled, and past site visit appointments</p>
            </div>
            <button
              type="button"
              onClick={() => void loadMyPropertyVisits()}
              className="text-xs font-semibold text-blue-600 hover:text-blue-700 px-3 py-1.5 rounded-lg bg-blue-50 hover:bg-blue-100 transition-colors"
            >
              Refresh
            </button>
          </div>
          {visitsError ? (
            <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              {visitsError}
            </div>
          ) : visitsLoading && myPropertyVisits.length === 0 ? (
            <p className="text-sm text-slate-500 py-4">Loading your property visits...</p>
          ) : myPropertyVisits.length === 0 ? (
            <p className="text-sm text-slate-500 py-4">No scheduled property visits yet. Ask the AI advisor to book a site visit anytime.</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {myPropertyVisits.map((visit) => {
                const statusLower = String(visit.booking_status || "").toLowerCase();
                const canModify = statusLower === "confirmed" || statusLower === "rescheduled";
                return (
                  <div key={visit.id} className="space-y-2">
                    <VisitorPass booking={visit} />
                    {canModify && (
                      <div className="flex items-center justify-end gap-2 px-1">
                        <button
                          type="button"
                          onClick={() => {
                            setVisitActionError(null);
                            setRescheduleVisit(visit);
                            setRescheduleDate(String(visit.visit_date || ""));
                            setRescheduleTime(String(visit.visit_time || "11:00 AM - 12:00 PM"));
                            setRescheduleReason("");
                          }}
                          className="text-xs font-semibold text-amber-700 hover:text-amber-800 px-3 py-1.5 rounded-lg bg-amber-50 hover:bg-amber-100 border border-amber-200 transition-colors"
                        >
                          Reschedule
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setVisitActionError(null);
                            setCancelVisit(visit);
                            setCancelReason("");
                          }}
                          className="text-xs font-semibold text-rose-700 hover:text-rose-800 px-3 py-1.5 rounded-lg bg-rose-50 hover:bg-rose-100 border border-rose-200 transition-colors"
                        >
                          Cancel Visit
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
          {rescheduleVisit && (
            <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
              <div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-xl space-y-4">
                <h4 className="text-base font-bold text-slate-900">Reschedule Property Visit</h4>
                <p className="text-xs text-slate-600">
                  {rescheduleVisit.property_name} ({rescheduleVisit.visiting_id})
                </p>
                {visitActionError && (
                  <div role="alert" className="rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
                    {visitActionError}
                  </div>
                )}
                <div className="space-y-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">New Visit Date</label>
                    <input
                      type="date"
                      value={rescheduleDate}
                      onChange={(e) => setRescheduleDate(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">New Time Slot</label>
                    <select
                      value={rescheduleTime}
                      onChange={(e) => setRescheduleTime(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                    >
                      <option value="10:00 AM - 11:00 AM">10:00 AM - 11:00 AM</option>
                      <option value="11:00 AM - 12:00 PM">11:00 AM - 12:00 PM</option>
                      <option value="02:00 PM - 03:00 PM">02:00 PM - 03:00 PM</option>
                      <option value="04:00 PM - 05:00 PM">04:00 PM - 05:00 PM</option>
                      <option value="05:00 PM - 06:00 PM">05:00 PM - 06:00 PM</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">Reason (Optional)</label>
                    <select
                      value={rescheduleReason}
                      onChange={(e) => setRescheduleReason(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                    >
                      <option value="">No specific reason</option>
                      <option value="Schedule conflict">Schedule conflict</option>
                      <option value="Travel delay">Travel delay</option>
                      <option value="Prefer a different time slot">Prefer a different time slot</option>
                    </select>
                  </div>
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    disabled={visitActionLoading}
                    onClick={() => setRescheduleVisit(null)}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100"
                  >
                    Close
                  </button>
                  <button
                    type="button"
                    disabled={visitActionLoading || !rescheduleDate}
                    onClick={() => void handleCustomerReschedule()}
                    className="px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50"
                  >
                    {visitActionLoading ? "Saving..." : "Confirm Reschedule"}
                  </button>
                </div>
              </div>
            </div>
          )}
          {cancelVisit && (
            <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
              <div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-xl space-y-4">
                <h4 className="text-base font-bold text-slate-900">Cancel Property Visit</h4>
                <p className="text-xs text-slate-600">
                  Are you sure you want to cancel your visit to <strong>{cancelVisit.property_name}</strong> ({cancelVisit.visiting_id})?
                </p>
                {visitActionError && (
                  <div role="alert" className="rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
                    {visitActionError}
                  </div>
                )}
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">Cancellation Reason (Optional)</label>
                  <select
                    value={cancelReason}
                    onChange={(e) => setCancelReason(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
                  >
                    <option value="">No specific reason</option>
                    <option value="Plans changed">Plans changed</option>
                    <option value="Considering other properties">Considering other properties</option>
                    <option value="Will rebook later">Will rebook later</option>
                  </select>
                </div>
                <div className="flex justify-end gap-2 pt-2">
                  <button
                    type="button"
                    disabled={visitActionLoading}
                    onClick={() => setCancelVisit(null)}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100"
                  >
                    Keep Visit
                  </button>
                  <button
                    type="button"
                    disabled={visitActionLoading}
                    onClick={() => void handleCustomerCancel()}
                    className="px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-rose-600 hover:bg-rose-700 disabled:opacity-50"
                  >
                    {visitActionLoading ? "Cancelling..." : "Confirm Cancellation"}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
        </div>
      </div>
    </ProtectedRoute>
  );
}
