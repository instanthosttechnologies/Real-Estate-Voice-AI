import asyncio
import json
import logging
import math
import struct
import uuid
from typing import Any, AsyncIterator, Callable, Dict, List, Optional
from app.services import company_advisor, company_visit_voice, company_gallery_voice, company_search_memory_voice, company_model_voice
from app.services.voice.base import (
    AudioFormat,
    AudioOutputPayload,
    ToolUseRequestPayload,
    TranscriptDeltaPayload,
    VoiceDriver,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.real_estate.requirements import extract_requirements_from_text
from app.services.real_estate.utterance import (
    extract_property_ordinal,
    is_show_all_request,
    normalize_property_terms,
)

logger = logging.getLogger("mock_voice_driver")


class MockVoiceDriver(VoiceDriver):
    """
    Mock Voice Driver providing zero-cost, deterministic local testing of real-time voice sessions.
    Simulates speech-to-text, text-to-speech PCM audio generation, LLM reasoning,
    tool invocation requests, and interruption handling without any AWS credentials or cloud calls.
    """

    def __init__(
        self,
        model_id: str = "amazon.nova-2-5-sonic",
        enable_synthetic_tones: bool = True,
    ):
        self._model_id = model_id
        self.enable_synthetic_tones = enable_synthetic_tones
        self._session_queues: Dict[str, asyncio.Queue] = {}
        self._interrupted_sessions: Dict[str, bool] = {}
        self._session_tools: Dict[str, List[Dict[str, Any]]] = {}
        self._session_preambles: Dict[str, str] = {}
        self._session_speech_frames: Dict[str, int] = {}
        self._session_silence_frames: Dict[str, int] = {}
        self._session_turn_count: Dict[str, int] = {}
        self._session_audio_frame_count: Dict[str, int] = {}
        self._session_renewals: Dict[str, int] = {}
        self._session_preamble_callbacks: Dict[str, Optional[Callable[[], str]]] = {}
        self._session_languages: Dict[str, str] = {}
        self._session_voices: Dict[str, str] = {}
        self._last_searched_properties: Dict[str, List[Dict[str, Any]]] = {}
        self._selected_properties: Dict[str, Dict[str, Any]] = {}

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def model_id(self) -> str:
        return self._model_id

    async def set_language(self, session_id: str, language: str, voice_id: Optional[str] = None) -> None:
        if session_id not in self._session_queues:
            raise ValueError("Voice session is not initialized.")
        self._session_languages[session_id] = language
        if voice_id:
            self._session_voices[session_id] = voice_id

    def _generate_synthetic_pcm_audio(
        self,
        duration_ms: int = 500,
        sample_rate: int = 24000,
        freq: float = 440.0,
    ) -> bytes:
        """Generates an audible, pleasant 16-bit mono PCM acoustic waveform representing synthesized speech."""
        num_samples = int(sample_rate * (duration_ms / 1000.0))
        samples = bytearray()
        fade_samples = max(1, int(sample_rate * 0.05))
        for i in range(num_samples):
            t = i / sample_rate
            fade_in = min(1.0, i / fade_samples)
            fade_out = min(1.0, (num_samples - i) / fade_samples)
            envelope = min(fade_in, fade_out)
            # Harmonic blend simulating pleasant synthesized voice phoneme
            wave = (
                0.60 * math.sin(2.0 * math.pi * freq * t)
                + 0.25 * math.sin(2.0 * math.pi * (freq * 1.5) * t)
                + 0.15 * math.sin(2.0 * math.pi * (freq * 2.0) * t)
            )
            sample_val = int(wave * envelope * 12000.0)
            sample_val = max(-32768, min(32767, sample_val))
            samples.extend(struct.pack("<h", sample_val))
        return bytes(samples)

    def _calculate_audio_energy(self, audio_bytes: bytes) -> float:
        """Calculates RMS amplitude of 16-bit linear PCM audio chunk without logging raw audio."""
        if len(audio_bytes) < 2:
            return 0.0
        num_samples = len(audio_bytes) // 2
        sum_squares = 0
        stride = 4
        sampled_count = 0
        for i in range(0, len(audio_bytes) - 1, 2 * stride):
            sample = struct.unpack_from("<h", audio_bytes, i)[0]
            sum_squares += sample * sample
            sampled_count += 1
        if sampled_count == 0:
            return 0.0
        return math.sqrt(sum_squares / sampled_count)

    async def start_session(
        self,
        session_id: str,
        prompt_preamble: str,
        tools: List[Dict[str, Any]],
        audio_format: AudioFormat = AudioFormat.PCM_24KHZ_16BIT_MONO,
        max_duration: Optional[int] = None,
        preamble_callback: Optional[Callable[[], str]] = None,
        customer_name: Optional[str] = None,
        voice_id: Optional[str] = None,
        language: Optional[str] = None,
    ) -> None:
        queue: asyncio.Queue = asyncio.Queue()
        self._session_queues[session_id] = queue
        self._interrupted_sessions[session_id] = False
        self._session_tools[session_id] = tools
        self._session_preambles[session_id] = prompt_preamble
        self._session_speech_frames[session_id] = 0
        self._session_silence_frames[session_id] = 0
        self._session_turn_count[session_id] = 0
        self._session_audio_frame_count[session_id] = 0
        self._session_preamble_callbacks[session_id] = preamble_callback
        lang = language or "en-US"
        self._session_languages[session_id] = lang
        chosen_voice = voice_id or ("kiara" if lang.lower().startswith("hi") else "matthew")
        self._session_voices[session_id] = chosen_voice

        # 1. Emit SESSION_STARTED
        await queue.put(
            VoiceServerEvent(
                event_type=VoiceEventType.SESSION_STARTED,
                session_id=session_id,
                data={
                    "model_id": self._model_id,
                    "provider": "mock",
                    "driver_mode": "MOCK",
                    "audio_format": audio_format.value,
                    "sample_rate": 24000 if audio_format == AudioFormat.PCM_24KHZ_16BIT_MONO else 16000,
                    "speech_enabled": self.enable_synthetic_tones,
                    "customer_name": customer_name,
                    "language": lang,
                    "voice_id": chosen_voice,
                },
            )
        )

        # 2. Emit initial conversational greeting from voice assistant
        display_name = customer_name.strip() if customer_name else None
        is_hindi = lang.lower().startswith("hi")
        is_male = chosen_voice.lower() in ("arjun", "matthew")

        if is_hindi:
            if is_male:
                greeting = f"स्वागत है! यहाँ आने के लिए धन्यवाद। नमस्ते {display_name} जी! मैं आपका प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकता हूँ?" if display_name else "स्वागत है! यहाँ आने के लिए धन्यवाद। मैं आपका प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकता हूँ?"
            else:
                greeting = f"स्वागत है! यहाँ आने के लिए धन्यवाद। नमस्ते {display_name} जी! मैं आपकी प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकती हूँ?" if display_name else "स्वागत है! यहाँ आने के लिए धन्यवाद। मैं आपकी प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकती हूँ?"
        else:
            first_name = display_name.split()[0].strip(",.!") if display_name else None
            if first_name and first_name.islower():
                first_name = first_name.capitalize()
            greeting = (
                f"Welcome, {first_name}! I'm your property assistant. How can I help you today?"
                if first_name else
                "Welcome! Thank you for being here. I'm your property assistant. How can I help you?"
            )

        if [t.get("toolSpec", {}).get("name") for t in tools] == ["query_business_dataset"]:
            greeting = "Welcome! How can I help you with the published catalogue today?"

        if "READ-ONLY CONNECTION RECOVERY:" in prompt_preamble:
            from app.services.voice.recovery import RECOVERY_NOTICE
            greeting = RECOVERY_NOTICE

        await queue.put(
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="assistant",
                    delta=greeting,
                    is_final=True,
                ),
            )
        )
        if self.enable_synthetic_tones:
            # Emit greeting synthetic audible audio for playback and robot lip-sync
            greeting_audio = self._generate_synthetic_pcm_audio(duration_ms=1800, freq=440.0)
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.AUDIO_OUTPUT,
                    session_id=session_id,
                    audio_payload=AudioOutputPayload(
                        audio_bytes=greeting_audio,
                        sample_rate=24000,
                    ),
                )
            )

    async def send_audio_chunk(self, session_id: str, audio_bytes: bytes) -> None:
        """Reject offline microphone audio because no local speech recognizer is configured."""
        if session_id not in self._session_queues:
            logger.warning(f"[MockVoiceDriver] Audio chunk received for unknown session: {session_id[:8]}...")
            return
        logger.debug(
            "[VoiceDiagnostic] source=mock_offline input=audio ignored reason=no_local_stt "
            "sample_rate=24000 channels=1 bytes=%d",
            len(audio_bytes),
        )

    async def send_text_input(self, session_id: str, text: str) -> None:
        """Processes conversational customer utterances and generates simulated model turns / tool calls."""
        if session_id not in self._session_queues:
            raise ValueError(f"Session {session_id} not initialized.")

        queue = self._session_queues[session_id]
        clean_text = text.strip()

        # 1. Echo user transcript
        await queue.put(
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="user",
                    delta=clean_text,
                    is_final=True,
                ),
            )
        )

        # 2. Check for deterministic test tool triggers: "TEST_TOOL:<tool_name>:<json_args>"
        if clean_text.startswith("TEST_TOOL:"):
            parts = clean_text.split(":", 2)
            tool_name = parts[1]
            args = json.loads(parts[2]) if len(parts) > 2 else {}
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id=session_id,
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name=tool_name,
                        tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                        arguments=args,
                    ),
                )
            )
            return

        # Company read-only sessions advertise only the universal query tool.
        # Do not run platform-specific mock intent detection in this mode.
        names = {t.get("toolSpec", {}).get("name") for t in self._session_tools.get(session_id, [])}
        if "query_business_dataset" in names and names <= {"query_business_dataset", company_advisor.TOOL_NAME, company_visit_voice.TOOL_NAME, company_gallery_voice.TOOL_NAME, company_search_memory_voice.TOOL_NAME, company_model_voice.TOOL_NAME}:
            advisor = company_advisor.TOOL_NAME in names and company_advisor.explicit_advisor_request(clean_text)
            visit = company_visit_voice.TOOL_NAME in names and company_visit_voice.parse_confirmation(clean_text) is not None
            gallery = company_gallery_voice.TOOL_NAME in names and company_gallery_voice.is_gallery_request(clean_text)
            memory = company_search_memory_voice.TOOL_NAME in names and company_search_memory_voice.explicit_recall(clean_text)
            models = company_model_voice.TOOL_NAME in names and company_model_voice.explicit_query(clean_text) is not None
            await queue.put(VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name=company_advisor.TOOL_NAME if advisor else company_visit_voice.TOOL_NAME if visit else company_gallery_voice.TOOL_NAME if gallery else company_search_memory_voice.TOOL_NAME if memory else company_model_voice.TOOL_NAME if models else "query_business_dataset",
                    tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                    arguments={} if advisor or visit or gallery or memory or models else {"query": clean_text},
                ),
            ))
            return

        from app.services.voice.recovery import explicit_recommendation_recall
        if "get_session_preferences" in names and explicit_recommendation_recall(clean_text):
            await queue.put(VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST, session_id=session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="get_session_preferences", tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                    arguments={"scope": "recovered_recommendations"},
                ),
            ))
            return

        # 3. Conversational intent detection for natural simulation
        t = normalize_property_terms(clean_text)
        requirements = extract_requirements_from_text(clean_text)
        ordinal = extract_property_ordinal(clean_text)
        is_hindi = self._session_languages.get(session_id, "en-US").lower().startswith("hi") or any(
            "\u0900" <= c <= "\u097f" for c in clean_text
        )

        # A. Show Property Images intent
        if any(w in t for w in ["picture", "pictures", "photo", "photos", "image", "images", "gallery", "तस्वीरें", "तस्वीर", "फोटो", "फोटोज", "इमेज"]):
            last_props = self._last_searched_properties.get(session_id, [])
            target = (
                last_props[ordinal - 1]
                if ordinal and 0 < ordinal <= len(last_props)
                else self._selected_properties.get(session_id) or (last_props[0] if last_props and ordinal is None else None)
            )
            if not target:
                reply = "पहले दिखाई गई सूची में वह विकल्प नहीं है।" if is_hindi else "That option is not in the current recommendation list."
                await queue.put(VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id=session_id,
                    transcript_payload=TranscriptDeltaPayload(role="assistant", delta=reply, is_final=True),
                ))
                return
            self._selected_properties[session_id] = target
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id=session_id,
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="show_property_images",
                        tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                        arguments={"project_id": target.get("project_id")},
                    ),
                )
            )
            return

        # A2. Offers and Discounts intent
        if any(w in t for w in ["offer", "offers", "discount", "discounts", "deal", "deals", "benefit", "benefits", "छूट", "ऑफर", "डिस्काउंट"]):
            last_props = self._last_searched_properties.get(session_id, [])
            target = self._selected_properties.get(session_id)
            if not target:
                reply = "कृपया पहले कोई प्रॉपर्टी चुनें।" if is_hindi else "Please select a property first."
                await queue.put(VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id=session_id,
                    transcript_payload=TranscriptDeltaPayload(role="assistant", delta=reply, is_final=True),
                ))
                return
            proj_ident = target.get("project_id") or target.get("project_name")
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id=session_id,
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="get_property_offers",
                        tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                        arguments={"project_identifier": str(proj_ident)},
                    ),
                )
            )
            return

        # Offline preview can only collect a preferred time; it cannot verify or book.
        visit_terms = (
            "visit", "site", "tour", "appointment", "book", "saturday", "sunday", "weekend", "schedule",
            "\u0938\u093e\u0907\u091f", "\u0935\u093f\u091c\u093c\u093f\u091f", "\u0936\u0928\u093f\u0935\u093e\u0930",
            "\u0930\u0935\u093f\u0935\u093e\u0930", "\u0926\u0947\u0916\u0928\u0947 \u0906\u0928\u093e",
            "\u0926\u0947\u0916\u0928\u0947 \u091c\u093e\u0928\u093e", "\u0918\u0942\u092e\u0928\u0947 \u0906\u0928\u093e",
            "\u0918\u0942\u092e\u0928\u0947 \u091c\u093e\u0928\u093e", "\u092e\u0941\u0932\u093e\u0915\u093e\u0924",
        )
        if any(term in clean_text.lower() for term in visit_terms):
            reply = (
                "\u092e\u0947\u0930\u0947 \u092a\u093e\u0938 \u0907\u0938 \u092a\u094d\u0930\u0949\u092a\u0930\u094d\u091f\u0940 \u0915\u0947 \u0935\u093f\u091c\u093c\u093f\u091f \u0938\u092e\u092f \u092f\u093e \u0909\u092a\u0932\u092c\u094d\u0927\u0924\u093e \u0915\u0940 \u092a\u0941\u0937\u094d\u091f\u093f \u0928\u0939\u0940\u0902 \u0939\u0948\u0964 \u0906\u092a \u0915\u094c\u0928-\u0938\u0940 \u0924\u093e\u0930\u0940\u0916 \u0914\u0930 \u0938\u092e\u092f \u092a\u0938\u0902\u0926 \u0915\u0930\u0947\u0902\u0917\u0947? \u0906\u092a\u0915\u093e \u0905\u0928\u0941\u0930\u094b\u0927 \u0905\u092a\u0941\u0937\u094d\u091f \u0930\u0939\u0947\u0917\u093e।"
                if is_hindi else
                "I don't have verified visiting hours or availability. What date and time would you prefer? Your request would be unconfirmed."
            )
            await queue.put(VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=session_id,
                transcript_payload=TranscriptDeltaPayload(role="assistant", delta=reply, is_final=True),
            ))
            return

        # B2. Broad "I'm looking for a property" inquiry -> Ask property category
        is_broad_property_interest = (
            ("looking for a property" in t or "i am looking for a property" in t or "need a property" in t or "want a property" in t or "buying a property" in t or "interested in a property" in t or "प्रॉपर्टी चाहिए" in t or "प्रॉपर्टी देख रहा" in t or "property chahiye" in t)
            and not any(k in t for k in ["residential", "commercial", "industrial", "2bhk", "3bhk", "1bhk", "flat", "office", "plot", "rent", "lease"])
        )
        if is_broad_property_interest:
            if is_hindi:
                reply = "क्या आप आवासीय (residential), वाणिज्यिक (commercial), या औद्योगिक (industrial) प्रॉपर्टी देख रहे हैं?"
            else:
                reply = "Are you looking for residential, commercial, or industrial property?"
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id=session_id,
                    transcript_payload=TranscriptDeltaPayload(role="assistant", delta=reply, is_final=True),
                )
            )
            if self.enable_synthetic_tones:
                await queue.put(
                    VoiceServerEvent(
                        event_type=VoiceEventType.AUDIO_OUTPUT,
                        session_id=session_id,
                        audio_payload=AudioOutputPayload(
                            audio_bytes=self._generate_synthetic_pcm_audio(duration_ms=150),
                            sample_rate=24000,
                        ),
                    )
                )
            return

        # C. Ordinal selection/details and property search use the shared requirements parser.
        if ordinal is not None and any(token in t for token in ("property", "properties", "details", "about", "show", "select", "choose", "price", "photos")):
            last_props = self._last_searched_properties.get(session_id, [])
            if ordinal > len(last_props):
                reply = "\u0935\u0939 \u0935\u093f\u0915\u0932\u094d\u092a \u0926\u093f\u0916\u093e\u0908 \u0917\u0908 \u0938\u0942\u091a\u0940 \u092e\u0947\u0902 \u0928\u0939\u0940\u0902 \u0939\u0948\u0964" if is_hindi else "That option is not in the current recommendation list."
                await queue.put(VoiceServerEvent(event_type=VoiceEventType.TRANSCRIPT_DELTA, session_id=session_id, transcript_payload=TranscriptDeltaPayload(role="assistant", delta=reply, is_final=True)))
                return
            target = last_props[ordinal - 1]
            self._selected_properties[session_id] = target
            asks_price = any(word in t for word in ("price", "cost"))
            await queue.put(VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="get_property_price" if asks_price else "get_property_details",
                    tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                    arguments={"unit_id": target.get("project_id")},
                ),
            ))
            return

        selected = self._selected_properties.get(session_id)
        if selected and any(token in t for token in ("price", "cost", "features", "amenities", "details", "main features")):
            wants_price = any(token in t for token in ("price", "cost"))
            await queue.put(VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="get_property_price" if wants_price else "get_property_details",
                    tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                    arguments={"unit_id": selected.get("project_id")},
                ),
            ))
            return

        has_search_intent = (
            is_show_all_request(clean_text)
            or requirements.preferred_city is not None
            or requirements.preferred_location is not None
            or requirements.property_type is not None
            or requirements.configuration_type is not None
            or requirements.budget_min is not None
            or requirements.budget_max is not None
            or any(word in t for word in ("search", "looking for", "need a property", "want a property", "property", "properties"))
        )
        if has_search_intent:
            if requirements.property_type and not requirements.preferred_city and not requirements.preferred_location:
                reply = "आप किस शहर या इलाके में देख रहे हैं?" if is_hindi else "Which city or area do you prefer?"
                await queue.put(VoiceServerEvent(event_type=VoiceEventType.TRANSCRIPT_DELTA, session_id=session_id, transcript_payload=TranscriptDeltaPayload(role="assistant", delta=reply, is_final=True)))
                return

            show_all = is_show_all_request(clean_text)
            args_dict: Dict[str, Any] = {
                "limit": 100 if show_all else 3,
                "currency": requirements.currency,
                "show_all": show_all,
            }
            if requirements.preferred_city:
                args_dict["city"] = requirements.preferred_city
            if requirements.preferred_location:
                args_dict["location_query"] = requirements.preferred_location
            if requirements.property_type:
                args_dict["property_type"] = requirements.property_type
            if requirements.configuration_type:
                args_dict["configuration_type"] = requirements.configuration_type
            if requirements.budget_min is not None:
                args_dict["min_budget"] = float(requirements.budget_min)
            if requirements.budget_max is not None:
                args_dict["max_budget"] = float(requirements.budget_max)
            args_dict["required_amenities"] = requirements.desired_amenities
            await queue.put(VoiceServerEvent(
                event_type=VoiceEventType.TOOL_USE_REQUEST,
                session_id=session_id,
                tool_request_payload=ToolUseRequestPayload(
                    tool_name="search_properties",
                    tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                    arguments=args_dict,
                ),
            ))
            return
        elif any(w in t for w in ["human", "agent", "broker", "transfer", "representative", "एजेंट", "सलाहकार"]):
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.TOOL_USE_REQUEST,
                    session_id=session_id,
                    tool_request_payload=ToolUseRequestPayload(
                        tool_name="transfer_to_human",
                        tool_use_id=f"mock_call_{uuid.uuid4().hex[:8]}",
                        arguments={
                            "reason": "Customer requested human advisor assistance",
                            "department": "sales",
                        },
                    ),
                )
            )
        else:
            # Default conversational response
            if is_hindi:
                reply = (
                    f"मैं आपकी आवश्यकता समझ गई: '{clean_text}'। "
                    "क्या मैं आपके लिए उपयुक्त प्रॉपर्टी खोजूँ या कीमत बताऊँ?"
                )
            else:
                reply = (
                    f"I understand your requirement: '{clean_text}'. "
                    "Would you like me to find suitable properties or check pricing?"
                )
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.TRANSCRIPT_DELTA,
                    session_id=session_id,
                    transcript_payload=TranscriptDeltaPayload(
                        role="assistant",
                        delta=reply,
                        is_final=True,
                    ),
                )
            )
            if self.enable_synthetic_tones:
                await queue.put(
                    VoiceServerEvent(
                        event_type=VoiceEventType.AUDIO_OUTPUT,
                        session_id=session_id,
                        audio_payload=AudioOutputPayload(
                            audio_bytes=self._generate_synthetic_pcm_audio(duration_ms=150),
                        ),
                    )
                )

    async def send_tool_result(
        self,
        session_id: str,
        tool_use_id: str,
        result: Dict[str, Any],
        is_error: bool = False,
    ) -> None:
        """Synthesizes grounded conversational response from verified tool execution output."""
        if session_id not in self._session_queues:
            return

        queue = self._session_queues[session_id]
        is_hindi = self._session_languages.get(session_id, "en-US").lower().startswith("hi")

        if is_error:
            if result.get("tool_name") == "get_property_price":
                reply = "इस प्रॉपर्टी की कीमत की जानकारी अभी उपलब्ध नहीं है।" if is_hindi else "Price information for this property is currently unavailable."
            else:
                reply = f"क्षमा करें, समस्या आई: {result.get('error_message', 'Tool execution failed')}." if is_hindi else f"I apologize, but I encountered an issue: {result.get('error_message', 'Tool execution failed')}."
        else:
            data = result.get("data", {})
            tool_name = result.get("tool_name", "")

            if tool_name == "get_session_preferences" and data.get("scope") == "recovered_recommendations":
                reply = data.get("voice_summary") or "Earlier recommendations are unavailable."
            elif tool_name == "search_properties":
                props = data if isinstance(data, list) else (data.get("properties") or data.get("exact_matches") or [])
                if props:
                    if isinstance(data, dict) and data.get("show_all"):
                        props = data.get("all_matches") or props
                    self._last_searched_properties[session_id] = props
                    self._selected_properties[session_id] = props[0]
                    names = [str(item.get("project_name") or item.get("property_name") or "") for item in props[:3]]
                    names = [name for name in names if name]
                    if is_hindi:
                        reply = f"{len(props)} प्रॉपर्टी विकल्प स्क्रीन पर दिखाए हैं।"
                    else:
                        grounding = data.get("voice_grounding") if isinstance(data, dict) else None
                        names_text = ", ".join(names)
                        reply = grounding or (
                            f"I found {len(props)} matching properties. {names_text} is shown on your screen."
                            if names_text else f"I found {len(props)} matching properties. They are shown on your screen."
                        )
                    if any(item.get("is_demo_preview") for item in props):
                        reply = ("ये अप्रमाणित डेमो विकल्प हैं, प्रकाशित लिस्टिंग नहीं।" if is_hindi else
                                 "These are unverified demo previews, not published listings.")
                else:
                    if is_hindi:
                        reply = "इस शहर और श्रेणी में कोई प्रकाशित, सत्यापित लिस्टिंग नहीं मिली।"
                    else:
                        reply = data.get("voice_grounding") or "I couldn't find any published, verified listings matching those details."
            elif tool_name == "query_business_dataset" and {t.get("toolSpec", {}).get("name") for t in self._session_tools.get(session_id, [])} <= {"query_business_dataset", company_advisor.TOOL_NAME, company_visit_voice.TOOL_NAME, company_gallery_voice.TOOL_NAME, company_search_memory_voice.TOOL_NAME, company_model_voice.TOOL_NAME}:
                reply = data.get("voice_grounding") if data.get("found") else "No matching information is available in the published catalogue."
                reply = reply or "Please clarify the catalogue information you need."
            elif tool_name == "show_property_images":
                reply = "ज़रूर, ये रही तस्वीरें।" if is_hindi else "Sure, here are the pictures."
            elif tool_name == "get_property_price":
                pname = data.get("property_name") or data.get("project_name") or "the selected property"
                price_val = data.get("spoken_price_script")
                if not price_val or "unavailable" in str(price_val).lower() or "not applicable" in str(price_val).lower():
                    reply = "इस प्रॉपर्टी की कीमत की जानकारी अभी उपलब्ध नहीं है।" if is_hindi else f"Price information for {pname} is currently unavailable."
                elif data.get("is_demo_mode"):
                    reply = f"{pname} की संकेतात्मक डेमो कीमत: {price_val}" if is_hindi else f"{pname}: indicative demo price {price_val}"
                else:
                    reply = f"{pname} की कीमत {price_val} है।" if is_hindi else f"The price for {pname} is {price_val}."
            elif tool_name == "get_property_offers":
                if data.get("has_offers") and data.get("offers"):
                    first_o = data["offers"][0]
                    t_title = first_o.get("offer_title", "Special Developer Offer")
                    disc_v = first_o.get("discount_value")
                    disc_t = first_o.get("discount_type")
                    disc_str = f"{disc_v}%" if disc_t == "percentage" else (f"₹{disc_v:,.0f}" if disc_v else "")
                    cb = first_o.get("complimentary_benefit")
                    benefit_str = f" along with {cb}" if cb else ""
                    disc_part = f" of {disc_str} off" if disc_str else ""
                    if is_hindi:
                        reply = f"{first_o.get('property_name', 'इस प्रॉपर्टी')} पर सत्यापित डेवलपर ऑफर उपलब्ध है: {t_title}{disc_part}{benefit_str}।"
                    else:
                        reply = f"There is a confirmed developer offer for {first_o.get('property_name', 'this property')}: {t_title}{disc_part}{benefit_str}."
                else:
                    reply = "इस प्रॉपर्टी के लिए अभी कोई सत्यापित ऑफर उपलब्ध नहीं है।" if is_hindi else "I don't have a confirmed offer for this property right now."
            elif tool_name == "get_property_details":
                pname = data.get("project_name") or data.get("property_name") or "This property"
                raw_features = data.get("key_features") or data.get("verified_key_features") or []
                raw_amenities = data.get("amenities") or data.get("verified_amenities") or []
                if isinstance(raw_features, str):
                    raw_features = [item.strip() for item in raw_features.split(",") if item.strip()]
                if isinstance(raw_amenities, str):
                    raw_amenities = [item.strip() for item in raw_amenities.split(",") if item.strip()]
                highlights = list(dict.fromkeys([str(value) for value in raw_features + raw_amenities]))[:3]
                if data.get("is_demo_preview"):
                    reply = "यह अप्रमाणित डेमो प्रीव्यू है, प्रकाशित लिस्टिंग नहीं।" if is_hindi else "This is an unverified demo preview, not a published listing."
                elif highlights:
                    reply = f"{pname}: " + (", ".join(highlights) + "?" if is_hindi else ", ".join(highlights) + ".")
                else:
                    reply = (f"{pname} के सत्यापित फीचर अभी पुष्टि नहीं हैं।" if is_hindi else
                             f"Verified features and amenities for {pname} are not currently confirmed.")
            elif tool_name == "book_site_visit":
                if data.get("saved") is not True:
                    reply = "यह केवल एक सिमुलेशन था; आपकी विज़िट सेव या कन्फर्म नहीं हुई है।" if is_hindi else "This was only a simulation; your site visit was not saved or confirmed."
                else:
                    reply = data.get("spoken_confirmation") or "Your site visit has been saved and confirmed."
            elif tool_name == company_model_voice.TOOL_NAME:
                reply = "Amazon AI reviewed the published catalogue. " + (" ".join(str(r.get("voice_summary", "")) for r in data.get("records", [])[:2]) if data.get("found") else "No matching published information was found.")
            elif tool_name == company_search_memory_voice.TOOL_NAME:
                reply = "I recalled your saved preferences. " + (" ".join(str(r.get("voice_summary", "")) for r in data.get("records", [])[:2]) if data.get("found") else "No current properties match them.")
            elif tool_name == company_gallery_voice.TOOL_NAME:
                reply = data.get("customer_message") or "No published gallery was retrieved."
            elif tool_name == company_visit_voice.TOOL_NAME:
                reply = data.get("customer_message") or "No appointment or time slot has been confirmed."
            elif tool_name in ["transfer_to_human", "request_human_handoff", company_advisor.TOOL_NAME]:
                ticket = data.get("handoff_ticket_id")
                if data.get("saved") is not True or not ticket:
                    reply = "आपका अनुरोध सहेजा नहीं गया है।" if is_hindi else "Your handoff request was not saved."
                else:
                    reply = (f"आपका अनुरोध टिकट #{ticket} के साथ दर्ज किया गया है। संपर्क की पुष्टि नहीं हुई है।" if is_hindi else
                             f"Your request was recorded with ticket #{ticket}. A callback has not been confirmed.")
            else:
                reply = f"अनुरोध निष्पादित: {json.dumps(data)[:200]}" if is_hindi else f"I have executed the request. Details: {json.dumps(data)[:200]}"

        # Emit assistant response
        await queue.put(
            VoiceServerEvent(
                event_type=VoiceEventType.TRANSCRIPT_DELTA,
                session_id=session_id,
                transcript_payload=TranscriptDeltaPayload(
                    role="assistant",
                    delta=reply,
                    is_final=True,
                ),
            )
        )
        if self.enable_synthetic_tones:
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.AUDIO_OUTPUT,
                    session_id=session_id,
                    audio_payload=AudioOutputPayload(
                        audio_bytes=self._generate_synthetic_pcm_audio(duration_ms=250),
                    ),
                )
            )

    async def interrupt(self, session_id: str) -> None:
        """Interrupts assistant speech and drains queued audio."""
        if session_id not in self._session_queues:
            return

        self._interrupted_sessions[session_id] = True
        queue = self._session_queues[session_id]

        # Drain pending audio output events from queue
        remaining_events: List[VoiceServerEvent] = []
        while not queue.empty():
            try:
                evt = queue.get_nowait()
                if evt.event_type != VoiceEventType.AUDIO_OUTPUT:
                    remaining_events.append(evt)
            except asyncio.QueueEmpty:
                break

        for evt in remaining_events:
            await queue.put(evt)

        # Emit INTERRUPTED event
        await queue.put(
            VoiceServerEvent(
                event_type=VoiceEventType.INTERRUPTED,
                session_id=session_id,
                data={"status": "interrupted_by_user"},
            )
        )

    async def end_session(self, session_id: str) -> None:
        if session_id in self._session_queues:
            queue = self._session_queues[session_id]
            await queue.put(
                VoiceServerEvent(
                    event_type=VoiceEventType.SESSION_ENDED,
                    session_id=session_id,
                )
            )
            self._session_speech_frames.pop(session_id, None)
            self._session_silence_frames.pop(session_id, None)
            self._session_turn_count.pop(session_id, None)
            self._session_audio_frame_count.pop(session_id, None)
            self._session_renewals.pop(session_id, None)
            self._session_preamble_callbacks.pop(session_id, None)

    async def renew_stream(
        self,
        session_id: str,
        updated_preamble: Optional[str] = None,
    ) -> bool:
        """Simulates seamless stream renewal for mock sessions without disconnecting."""
        if session_id not in self._session_queues:
            return False
        if updated_preamble:
            self._session_preambles[session_id] = updated_preamble
        elif session_id in self._session_preamble_callbacks and self._session_preamble_callbacks[session_id]:
            try:
                cb = self._session_preamble_callbacks[session_id]
                self._session_preambles[session_id] = cb()
            except Exception as e:
                logger.warning(f"Error calling preamble callback in mock: {e}")
        self._session_renewals[session_id] = self._session_renewals.get(session_id, 0) + 1
        logger.info(f"[MockVoiceDriver] Simulated stream renewal #{self._session_renewals[session_id]} for session {session_id}")
        return True

    async def receive_events(self, session_id: str) -> AsyncIterator[VoiceServerEvent]:
        if session_id not in self._session_queues:
            raise ValueError(f"Session {session_id} not found.")

        queue = self._session_queues[session_id]
        while True:
            evt = await queue.get()
            yield evt
            if evt.event_type == VoiceEventType.SESSION_ENDED:
                break
