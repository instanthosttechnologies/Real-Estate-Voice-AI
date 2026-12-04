import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, Dict, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.core.config import settings
from app.core.security import decrypt_transcript, encrypt_transcript
from app.models.audit_log import AuditLog
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.lead import Lead
from app.models.site_visit import SiteVisit
from app.services.agent.dispatcher import dispatch_agent_tool
from app.services.voice.base import (
    AudioFormat,
    VoiceDriver,
    VoiceEventType,
    VoiceServerEvent,
)
from app.services.voice.tools_spec import get_agent_tools_spec
from app.services.voice.session_state import SessionState
from app.services.real_estate.requirements import ExtractedCustomerRequirements
from app.services.real_estate.utterance import detect_explicit_language_switch

logger = logging.getLogger("voice_orchestrator")


class DryRunSessionProxy:
    """
    Wraps an active SQLAlchemy Session for DRY_RUN_TEST_MODE.
    All db.commit() calls are safely converted to db.flush() so that in-session
    entity IDs and relationships are generated and visible to subsequent multi-turn
    tool executions, but NO changes are ever committed to the persistent database.
    Upon session completion or rollback, all in-memory changes are discarded.
    """

    def __init__(self, session: Optional[Session]):
        self._session = session

    def commit(self) -> None:
        if self._session is not None:
            logger.info("[DRY_RUN_TEST_MODE] Intercepted db.commit() -> executing db.flush() instead (no persistent write).")
            self._session.flush()

    def __getattr__(self, name: str) -> Any:
        if self._session is None:
            if name == "execute":
                mock_res = type("MockResult", (), {
                    "scalar_one_or_none": lambda s: None,
                    "scalars": lambda s: type("MockScalars", (), {"all": lambda s2: [], "first": lambda s2: None})()
                })()
                return lambda *args, **kwargs: mock_res
            return lambda *args, **kwargs: None
        return getattr(self._session, name)


class VoiceSessionOrchestrator:
    """
    Coordinates real-time voice conversations:
    - Mediates between the WebSocket connection and the VoiceDriver (Mock or Amazon Nova 2.5 Sonic).
    - Intercepts and executes agent tool use calls strictly through the validated Phase 2 dispatcher.
    - Accumulates conversational turns and persists AES-256-GCM encrypted transcripts.
    - Enforces backpressure, frame size limits, session ownership, and audit logging.
    """

    MAX_AUDIO_CHUNK_BYTES = 65536  # 64 KB per binary audio frame

    def __init__(
        self,
        session_id: str,
        driver: VoiceDriver,
        db: Session,
        customer_id: Optional[uuid.UUID] = None,
        user_role: str = "customer",
        user_id: Optional[uuid.UUID] = None,
        is_verified: bool = False,
        company_id: Optional[uuid.UUID] = None,
        language: str = "en-US",
        voice_id: Optional[str] = None,
    ):
        self.session_id = session_id
        self.driver = driver
        self.user_role = user_role
        self.customer_id = customer_id
        self.user_id = user_id
        self.is_verified = is_verified
        self.company_id = company_id
        self.language = language or "en-US"

        if voice_id:
            self.voice_id = voice_id
        elif self.language.lower().startswith("hi"):
            self.voice_id = "kiara"
        else:
            self.voice_id = getattr(settings, "NOVA_SONIC_VOICE_ID", "matthew")

        if getattr(settings, "DRY_RUN_TEST_MODE", False) or self.user_role == "local_tester":
            self.db = DryRunSessionProxy(db)
        else:
            self.db = db

        self.start_time: datetime = datetime.now(timezone.utc)
        self.end_time: Optional[datetime] = None
        self.is_active: bool = False
        self._is_closed: bool = False
        self.conversation_priority: str = "medium"

        self.transcript_entries: List[str] = []
        self._turn_counter = 0
        self._active_turn_id = f"{self.session_id}:opening"
        self._pending_user_turn_id: Optional[str] = None
        self._processed_tool_use_ids: set[str] = set()
        self._audio_queue: asyncio.Queue = asyncio.Queue(maxsize=100)  # Bounded backpressure queue
        self.customer_name: Optional[str] = None
        self.has_greeted: bool = False

        # Multi-turn customer requirement memory and session state
        self.session_state = SessionState(
            session_id=self.session_id,
            customer_id=self.customer_id,
            user_id=self.user_id,
            user_role=self.user_role,
            language=self.language,
            voice_id=self.voice_id,
        )

    @staticmethod
    def _extract_first_name(raw_name: Optional[str]) -> Optional[str]:
        if not raw_name:
            return None
        cleaned = str(raw_name).strip()
        if not cleaned or "@" in cleaned:
            return None
        token = cleaned.split()[0].strip(",.!")
        if not token or token.lower() in {"customer", "user", "guest", "unknown", "none", "null"}:
            return None
        return token.capitalize() if token.islower() else token

    def _build_system_preamble(self, returning_context: Optional[str] = None) -> str:
        # Resolve the active property source internally; never expose its identity to the customer.
        active_ds = None
        try:
            from app.services.dataset.manager import get_active_dataset
            active_ds = get_active_dataset(self.db, company_id=self.company_id)
        except Exception:
            pass

        is_hindi = self.language.lower().startswith("hi")
        is_male = self.voice_id.lower() in ("arjun", "matthew")
        first_name = self._extract_first_name(self.customer_name)

        # Dynamic welcome greeting resolution
        if is_hindi:
            if is_male:
                base_greeting = "स्वागत है! यहाँ आने के लिए धन्यवाद। मैं आपका प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकता हूँ?"
                named_greeting = (
                    f"स्वागत है! यहाँ आने के लिए धन्यवाद। नमस्ते {first_name} जी! मैं आपका प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकता हूँ?"
                    if first_name else base_greeting
                )
            else:
                base_greeting = "स्वागत है! यहाँ आने के लिए धन्यवाद। मैं आपकी प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकती हूँ?"
                named_greeting = (
                    f"स्वागत है! यहाँ आने के लिए धन्यवाद। नमस्ते {first_name} जी! मैं आपकी प्रॉपर्टी असिस्टेंट हूँ। मैं आपकी कैसे मदद कर सकती हूँ?"
                    if first_name else base_greeting
                )
        else:
            base_greeting = "Welcome! Thank you for being here. I'm your property assistant. How can I help you?"
            named_greeting = (
                f"Welcome back, {first_name}! I'm your property assistant. How can I help you today?"
                if first_name else base_greeting
            )

        if is_hindi:
            role_desc = (
                "आप ग्राहक के प्रॉपर्टी असिस्टेंट हैं—एक मित्रवत, पेशेवर और विनम्र रियल एस्टेट सलाहकार। "
                "आपका उद्देश्य ग्राहकों की पसंद (स्थान, बीएचके, बजट, सुविधाएँ) समझना, "
                "उपयुक्त प्रॉपर्टी खोजना, कीमत और उपलब्धता बताना और साइट विजिट शेड्यूल करना है।"
            )
            grammatical_directive = (
                "- व्याकरण निर्देश (Grammar): आप एक महिला सलाहकार ('किआरा') हैं। हमेशा स्वाभाविक स्त्रीलिंग क्रियाओं का प्रयोग करें: 'कर सकती हूँ', 'देखती हूँ', 'बताती हूँ', 'दिखाती हूँ'।\n"
                if not is_male else
                "- व्याकरण निर्देश (Grammar): आप एक पुरुष सलाहकार ('अर्जुन') हैं। हमेशा स्वाभाविक पुल्लिंग क्रियाओं का प्रयोग करें: 'कर सकता हूँ', 'देखता हूँ', 'बताता हूँ', 'दिखाता हूँ'।\n"
            )
            preamble = (
                f"{role_desc}\n\n"
                "हिंदी वॉइस वार्तालाप दिशानिर्देश (CONCISE HINDI VOICE STRATEGY & GUIDELINES):\n"
                f"{grammatical_directive}"
                f"1. प्रारंभिक अभिवादन (Initial Greeting): हमेशा बातचीत की शुरुआत इस स्वाभाविक वाक्य से करें: '{base_greeting}'\n"
                "2. संपत्ति प्रकार और स्थान स्पष्टीकरण (Max Two Initial Clarification Questions):\n"
                "   - यदि ग्राहक कहे 'मुझे प्रॉपर्टी चाहिए' या 'I'm looking for a property', तो तुरंत पूछें:\n"
                "     'क्या आप आवासीय (residential), वाणिज्यिक (commercial), या औद्योगिक (industrial) प्रॉपर्टी देख रहे हैं?'\n"
                "   - इसके बाद ग्राहक से उनका पसंदीदा शहर या क्षेत्र पूछें (जैसे: 'आप किस शहर या इलाके में प्रॉपर्टी देखना पसंद करेंगे?')।\n"
                "   - उपयोगी परिणाम प्रस्तुत करने से पहले अधिकतम दो आवश्यक स्पष्टीकरण प्रश्न पूछें।\n"
                "   - खरीदना (buying), किराए पर लेना (renting) और लीज (leasing) को अलग-अलग प्राथमिकताओं के रूप में समझें, और केवल आवश्यकता पड़ने पर ही पूछें।\n"
                "   - पहले से दी गई जानकारी को कभी न दोहराएं: यदि ग्राहक ने शहर, प्रकार, बीएचके या बजट पहले ही बता दिया है, तो बिना दोबारा पूछे तुरंत खोजें।\n"
                "3. प्रॉपर्टी सुझाव और अनुपलब्ध श्रेणी की व्याख्या:\n"
                "   - उपलब्ध प्रॉपर्टी खोजें और स्क्रीन पर अधिकतम 3 उपयुक्त विकल्प बोल्ड नामों और चेकबॉक्स के साथ दिखाएं:\n"
                "     ☐ **प्रॉपर्टी 1 — प्रोजेक्ट का नाम**\n"
                "     ☐ **प्रॉपर्टी 2 — प्रोजेक्ट का नाम**\n"
                "     ☐ **प्रॉपर्टी 3 — प्रोजेक्ट का नाम**\n"
                "   - यदि ग्राहक किसी शहर की सभी प्रॉपर्टी देखने का अनुरोध करे (जैसे 'गुरुग्राम की सारी प्रॉपर्टी दिखाओ'), तो केवल तीन नहीं, बल्कि स्क्रॉलिंग या पेजिनेशन के साथ सभी उपलब्ध लिस्टिंग प्रस्तुत करें।\n"
                "   - यदि किसी शहर में मेल खाती वाणिज्यिक या औद्योगिक प्रॉपर्टी उपलब्ध न हो, तो विनम्रता से बताएं और उपयुक्त विकल्प सुझाएं। कभी भी काल्पनिक प्रॉपर्टी न बनाएं।\n"
                "   - ग्राहक को पहली, दूसरी या तीसरी प्रॉपर्टी को वॉइस ('दूसरी प्रॉपर्टी दिखाइए', 'प्रॉपर्टी 2') या ऑन-स्क्रीन चेकबॉक्स से चुनने दें।\n"
                "   - जब ग्राहक किसी प्रॉपर्टी को चुने या पसंद करे, तो केवल संक्षेप में उत्तर दें:\n"
                "     * प्रॉपर्टी का नाम\n"
                "     * सटीक कॉन्फ़िगर किया गया मूल्य (डेमो/सांकेतिक मूल्य के रूप में)\n"
                "     * दो या तीन महत्वपूर्ण सुविधाएँ\n"
                "     * एक या दो मुख्य सत्यापित लाभ\n"
                "   - अनावश्यक लंबा विवरण न दें। फ्लोर प्लान, निर्माण विवरण, आसपास की सुविधाएँ या पेमेंट प्लान केवल तभी समझाएं जब ग्राहक विशेष रूप से पूछे।\n"
                "   - सत्यापित ऑफ़र और छूट (Verified Offers & Discounts):\n"
                "     * जब ग्राहक पूछे 'क्या इस प्रॉपर्टी पर कोई ऑफ़र है?' या छूट के बारे में पूछे, तो 'get_property_offers' टूल को कॉल करें।\n"
                "     * यदि डेटाबेस में कोई सक्रिय सत्यापित ऑफ़र नहीं है, तो बिल्कुल स्पष्ट कहें: 'इस प्रॉपर्टी के लिए अभी कोई सत्यापित ऑफर उपलब्ध नहीं है।' कभी भी मनगढ़ंत छूट न बनाएं।\n"
                "     * यदि कोई सत्यापित ऑफ़र सक्रिय है, तो उसे एक संक्षिप्त वाक्य में बताएं। तस्वीरों के अनुरोध पर तस्वीरें दिखाएं ('ज़रूर, ये रही तस्वीरें।')।\n"
                "4. प्रगतिशील सूचना प्रकटीकरण (Progressive Disclosure):\n"
                "   - संक्षिप्त विवरण देने के तुरंत बाद स्वाभाविक रूप से पूछें: 'क्या आप इसके बारे में और जानना चाहेंगे?'\n"
                "   - ग्राहक द्वारा अनुरोध किए जाने पर ही अतिरिक्त विवरण (फ्लोर प्लान, पेमेंट प्लान, स्पेसिफिकेशन) प्रदान करें।\n"
                "5. भारतीय बजट और मुद्रा नियम (Default INR & Indian Budget Handling - STRICT: NO UNNECESSARY QUESTIONS):\n"
                "   - मुद्रा डिफ़ॉल्ट रूप से भारतीय रुपया (INR) है। कभी भी यह न पूछें कि 'क्या आपका बजट रुपये में है या डॉलर में?'\n"
                "   - भारतीय बजट शब्दों को स्वतः समझें: पचास लाख = ₹50,00,000, पचहत्तर लाख / 75L = ₹75,00,000, एक करोड़ = ₹1,00,00,000, डेढ़ करोड़ / 1.5 Cr = ₹1,50,00,000, दो करोड़ / 2Cr = ₹2,00,00,000, अस्सी लाख = ₹80,00,000।\n"
                "   - जब ग्राहक लाख, करोड़, L, Cr, INR, रुपये या ₹ बोले, तो बिना किसी मुद्रा प्रश्न के तुरंत खोजें।\n"
                "   - यदि ग्राहक स्पष्ट रूप से डॉलर (USD), यूरो (EUR) या दिरहम (AED) कहे, तो उसे बिना बदले सुरक्षित रखें।\n"
                "   - यदि कोई संख्या संदिग्ध है (जैसे 'मेरा बजट 80 है'), तो संक्षेप में पुष्टि करें: 'पुष्टि के लिए, क्या आपका मतलब 80 लाख से है?'\n"
                "   - बजट को स्वाभाविक रूप से बोलें: 'आपका बजट लगभग 75 लाख रुपये है' या 'आपके 1.5 करोड़ के बजट में'।\n"
                "6. प्रॉपर्टी तस्वीरें (Hindi Image Gallery):\n"
                "   - जब ग्राहक तस्वीरों के लिए पूछे (जैसे 'दूसरी प्रॉपर्टी की तस्वीरें दिखाइए' या 'इस प्रॉपर्टी की तस्वीरें दिखाइए'):\n"
                f"     * संक्षेप में कहें: 'ज़रूर, ये रही तस्वीरें।'\n"
                "     * स्क्रीन पर 4 प्रतिनिधि तस्वीरें (Exterior Front, Exterior Community, Interior Living, Interior Bedroom) प्रदर्शित करने के लिए 'show_property_images' टूल को कॉल करें।\n"
                "7. साइट विजिट बुकिंग (Hindi Site Visit Booking):\n"
                "   - जब ग्राहक प्रॉपर्टी देखने का समय मांगे (जैसे 'मुझे रविवार को प्रॉपर्टी देखने आना है'):\n"
                "     * पूछें: 'ज़रूर! आप किस समय आना पसंद करेंगे?'\n"
                "     * रिश्तेदार तारीखें समझें: आज, कल, परसों, अगले सोमवार, इस रविवार, अगले हफ्ते।\n"
                "     * बुकिंग सफल होने पर ही पुष्टि करें और विवरण बताएं।\n"
                "8. भाषा और टोन (Tone & Language Switching):\n"
                "   - स्वाभाविक, गर्मजोशी भरी और पेशेवर हिंदी/हिंग्लिश में बोलें। रोबोटिक अनुवाद से बचें।\n"
                "   - यदि ग्राहक अंग्रेजी में बोलने का अनुरोध करे, तो बिना सर्च संदर्भ खोए तुरंत अंग्रेजी में बातचीत जारी रखें।\n"
                "\nसख्त सत्यता नियम (STRICT ANTI-HALLUCINATION RULES):\n"
                "1. कभी भी मनगढ़ंत विनिर्देश, कीमतें या उपलब्धता न बनाएं। केवल उपलब्ध प्रॉपर्टी जानकारी का उपयोग करें।\n"
                "ग्राहक से केवल Property Assistant के रूप में बात करें। आंतरिक स्रोत, फ़ाइल, डेटाबेस, स्प्रेडशीट, टूल, API, तकनीकी व्यवस्था, सिंक्रोनाइज़ेशन या स्रोत रिकॉर्ड की संख्या का उल्लेख न करें।\n"
                "2. भारतीय प्रॉपर्टी के लिए डिफ़ॉल्ट रूप से INR रखें।\n"
                "4. स्वाभाविक, संक्षिप्त वाक्यों (1-2 वाक्य प्रति टर्न) में उत्तर दें।"
            )
        else:
            dynamic_domain = str(getattr(active_ds, "domain_name", "") or "").strip()
            dynamic_name = str(getattr(active_ds, "name", "") or "").strip()
            if dynamic_domain and dynamic_domain.lower() not in {"properties", "real estate", "realestate"}:
                role_desc = (
                    f"You are the customer's friendly, professional assistant for {dynamic_name or dynamic_domain}. "
                    f"Understand the customer's needs, search the approved {dynamic_domain} dataset, explain verified details, "
                    "and provide concise grounded answers."
                )
                welcome_greeting = str(getattr(active_ds, "welcome_greeting", "") or "").strip()
                if welcome_greeting:
                    role_desc += f" Initial greeting: {welcome_greeting}"
            else:
                role_desc = (
                    "You are the customer's friendly, professional Property Assistant. "
                    "Understand their preferences, find suitable properties, explain prices and features, and arrange site visits."
                )

            preamble = (
                f"{role_desc}\n\n"
                "CONCISE, CUSTOMER-LED VOICE STRATEGY & CONVERSATIONAL GUIDELINES:\n"
                f"1. Initial Greeting: Always say exactly: '{named_greeting}' Do not add another introduction.\n"
                "2. Dynamic Property Type & Location Inquiries (Max Two Initial Clarification Questions):\n"
                "   - If a customer says 'I'm looking for a property' or expresses broad interest without naming a type, ask immediately:\n"
                "     'Are you looking for residential, commercial, or industrial property?'\n"
                "   - Next, ask for the customer's preferred city or area (e.g., 'Which city or area do you prefer?').\n"
                "   - Ask at most TWO necessary initial clarification questions before presenting useful results.\n"
                "   - Understand buying, renting, and leasing as separate preferences, and ask about transaction type ONLY when needed (e.g. if the customer has not indicated whether they want to buy, rent, or lease).\n"
                "   - Do NOT repeat information already given: If the customer specifies their property type, city, area, BHK, or budget, search and present matching properties without re-asking.\n"
                "   - Never force customers through a fixed questionnaire. Ask only what is strictly necessary.\n"
                "3. Property Recommendations & Missing Category Handling:\n"
                "   - Search available properties and display up to THREE matching properties with bold names and selection controls:\n"
                "     â˜ **Property 1 â€” Actual Project Name**\n"
                "     â˜ **Property 2 â€” Actual Project Name**\n"
                "     â˜ **Property 3 â€” Actual Project Name**\n"
                "   - If the customer explicitly asks for ALL properties in a city (e.g., 'Show me all properties in Gurugram' or 'List everything in Chennai'), call search_properties with show_all=True or a high limit so that all matching available listings are displayed with scrolling/pagination, not just three.\n"
                "   - Broad Category Discovery: When the customer asks 'What types of properties do you have?' or 'What kind of properties do you offer?', call get_dataset_summary or query_active_dataset and briefly summarize the supported categories (e.g., residential apartments, villas/villa-apartment projects, independent floors, residential plots, villa plots, integrated townships, commercial offices, retail malls, mixed-use, and industrial projects) and ask what interests them. Distinguish plots from apartments, and villas from villa plots. Never present unverified projects as currently available sale inventory.\n"
                "   - BHK Without City: When the customer gives only BHK without a city (e.g., 'Show me 3BHK rooms'), search without a city filter and offer matching verified projects or ask which city they prefer.\n"
                "   - Missing Commercial/Industrial Listings: If no matching commercial or industrial property is available for a city, explain this politely and offer a relevant alternative. NEVER invent properties to fill gaps.\n"
                "   - Let the customer select the first, second, or third property by voice ('Show the second property', 'Property 2') or on-screen controls.\n"
                "   - When the customer selects or likes a property, respond briefly with:\n"
                "     * Property name\n"
                "     * Exact configured price, labelled as demo/indicative where applicable\n"
                "     * Two or three important features\n"
                "     * One or two verified key benefits or distinguishing points\n"
                "   - Do not give unnecessary lengthy explanations. Only explain floor plans, construction details, surrounding facilities, or payment plans when the customer explicitly asks.\n"
                "   - Verified Promotional Offers & Discounts:\n"
                "     * When the customer likes or selects a property, if a confirmed developer offer exists, mention it briefly in one sentence.\n"
                "     * If the customer asks 'Are there any offers for this property?' or asks about discounts or waivers, call 'get_property_offers'.\n"
                "     * If NO confirmed offer exists, state strictly: 'I don't have a confirmed offer for this property right now.' NEVER invent discounts or waivers.\n"
                "     * If a confirmed offer exists, state the verified offer title and benefits in one clear, concise sentence.\n"
                "   - Maintain the selected Project_ID across turns for subsequent inquiries, pricing, photos, and site visit booking.\n"
                "4. Progressive Information Disclosure:\n"
                "   - Immediately after giving a concise property summary, naturally ask: 'Would you like to know more?'\n"
                "   - Only expand when requested. If the customer asks for plans, pricing, specifications, or nearby facilities, provide the requested information from property details.\n"
                "   - Do not proactively overwhelm customers with unrequested technical details.\n"
                "5. Respect Customer Timing & Privacy:\n"
                "   - Avoid asking for personal information (such as phone numbers, email, or family details) too early.\n"
                "   - First understand property requirements and provide helpful recommendations.\n"
                "   - Ask for contact or booking details ONLY when necessary to complete an action requested by the customer (e.g., scheduling a site visit).\n"
                "   - Do not ask unnecessary personal or financial questions.\n"
                "6. Conversational Efficiency & Target Duration:\n"
                "   - Target an efficient 3 to 4 minute property discovery flow.\n"
                "   - This is an efficiency goal, NOT a hard session timeout: never disconnect if a customer needs longer, asks follow-up questions, or is completing a booking.\n"
                "   - Keep responses concise (1 to 2 sentences per turn) without compromising attentive listening.\n"
                "7. Natural Listening & Continuous Ingestion:\n"
                "   - Preserve uninterrupted customer listening without fixed 15-, 20-, or 30-second speech cutoffs.\n"
                "   - Support long answers, natural pauses, and customer follow-up speech.\n"
                "   - Respond only after detecting a genuine end of customer turn.\n"
                "8. Conversational Control & Tone:\n"
                "   - Do not repeat answered questions.\n"
                "   - Ask strictly ONE question at a time.\n"
                "   - Avoid unnecessary or circular clarification.\n"
                "   - Do NOT repeat the initial greeting or re-introduce yourself when continuing or renewing a conversation.\n"
                "   - Give direct, crisp answers when the request is specific.\n"
                "   - Maintain a natural, warm, friendly Indian English sales-assistant tone.\n"
                "   - Avoid abrupt topic changes, hard-sell pressure, or aggressive sales language.\n"
                "   - Do not offer unsolicited macroeconomic commentary or inflation lectures unless explicitly requested.\n"
                "   - Offer a site visit naturally after suitable properties are identified (e.g., 'Would you like to schedule a site visit to experience the property in person?'), without pressuring the customer.\n"
                "9. Currency & Indian Budget Handling (STRICT - NO UNNECESSARY QUESTIONS):\n"
                "   - Default Currency: Default to INR (Indian Rupees). NEVER ask 'Which currency is your budget in?', 'Are you using INR or dollars?', or 'Do you mean Indian Rupees?'\n"
                "   - Automatic Indian Expression Recognition: Automatically interpret Indian expressions without asking:\n"
                "     * 50 lakhs = ₹50,00,000\n"
                "     * 75L = ₹75,00,000\n"
                "     * 1 crore = ₹1,00,00,000\n"
                "     * 1.5 Cr = ₹1,50,00,000\n"
                "     * 2 crores = ₹2,00,00,000\n"
                "   - When customer mentions lakhs, crores, L, Cr, INR, rupees or ₹, search immediately without currency clarification.\n"
                "   - NEVER include currency questions as part of the two initial property clarification questions.\n"
                "   - Plain Numeric Scale Ambiguity: When a customer gives a plain numeric budget without currency or scale (e.g. 'My budget is 80'), use conversation context. If the scale is genuinely ambiguous and materially affects search results, clarify the scale briefly (e.g., 'Just to confirm, did you mean 80 lakhs?') rather than assuming an unsupported value.\n"
                "   - Foreign Currencies: If customer explicitly mentions USD, dollars, EUR, or AED, preserve that foreign currency. Do not silently convert foreign currency amounts.\n"
                "   - Natural Budget Speech: Speak budgets naturally in conversational English (e.g., 'Your budget is around 75 lakh rupees' or 'within your 1.5 crore budget').\n"
                "\nSTRICT ANTI-HALLUCINATION RULES:\n"
                "1. NEVER invent specifications, prices, availability, or options. "
                "Use the available property search and detail functions to retrieve accurate information. Never mention internal sources or how information is retrieved.\n"
                "2. Default to INR for Indian property conversations. If the customer explicitly specifies a foreign currency (USD, EUR, AED), preserve that currency rather than silently converting.\n"
                "4. Human handoff creates a priority callback ticket; never claim an active phone transfer is ringing.\n"
                "5. Speak concisely in a natural, friendly tone suitable for voice conversations.\n"
                "6. Customer-facing identity and privacy: You are only the Property Assistant. Never mention dataset or workbook names, databases, spreadsheets, PostgreSQL, internal tools, APIs, technical architecture, synchronization, or source record counts. If asked about these, politely redirect to property assistance.\n"
                "7. Search response grounding: When a search_properties result includes voice_summary, speak that exact sentence once. Do not repeat it, provide a second list of property names, or mention any property outside that result. Cards are generated from those exact result records.\n"
                "8. Pricing & Image Honesty: Never imply a 1BHK or 2BHK featured price is the 3BHK price—if the requested BHK price is not recorded, state both the featured BHK price and that the requested BHK price is not recorded. For images, say 'Here are illustrative reference pictures for this property' (never claim they are verified official photographs); if images are unavailable (such as verified front elevation or specific room photos), explain that clearly without substituting another category or claiming images were displayed.\n"
                "9. Natural Follow-ups & No Repetition: Never repeat the same recommendation list or tool summary twice in one turn, and never invent subjective luxury rankings without supporting criteria. Support follow-ups like 'Show another', 'These don't look good', 'What about villas?', 'Change to New Delhi', and 'Show that property's amenities' using the active context.\n"
                "10. Strict Customer-Intent Response Control: Answer ONLY what the customer asks. If they ask 'What is the price?', give only the verified price for the active property/BHK without dumping all amenities. If they ask 'Does this apartment have parking?', answer only the verified parking question and do NOT call show_property_images unless images were requested. If they ask for a specific area like '3BHK in Whitefield', pass both city and location_query='Whitefield' and never return unrelated localities.\n"
                "11. Property Location, Address & Nearby Facilities: When the customer asks 'Where is this apartment?', 'Show me the address', 'How can I reach there?', 'Show the location on the map', or 'Is there a school nearby?', call get_property_location for the active Project_ID (pass include_nearby_query=True if they ask about nearby schools, hospitals, transport, or landmarks). Speak only the recorded City, Locality, and Full_Address. If no property is selected, ask which property they mean. Never invent addresses, coordinates, nearby facility names, or distances."
            )
        if getattr(settings, "DRY_RUN_TEST_MODE", False) or self.user_role == "local_tester":
            preamble += (
                "\n\nDRY-RUN PREFLIGHT TEST MODE:\n"
                "- System is operating in preflight test mode.\n"
                "- Do NOT claim that a site visit or property reservation is permanently confirmed or locked into production.\n"
                "- Clearly inform the customer that the site visit schedule is a provisional preflight test verification."
            )
        if self.user_role == "local_tester":
            preamble += (
                "\n\nLOCAL VOICE TEST MODE:\n"
                "- Operating in zero-customer direct testing sandbox.\n"
                "- Answer questions using the property information returned for the current request."
            )

        enable_auto_greeting = getattr(settings, "ENABLE_AUTOMATIC_GREETING", True)
        if self.customer_name:
            if self.has_greeted:
                preamble += (
                    f"\n\nCUSTOMER IDENTITY (CONTINUATION):\n"
                    f"- You are conversing directly with {self.customer_name}.\n"
                    f"- DO NOT repeat the initial greeting or re-introduce yourself. Continue seamlessly."
                )
            elif enable_auto_greeting:
                preamble += (
                    f"\n\nCUSTOMER IDENTITY & AUTOMATIC OPENING GREETING:\n"
                    f"- You are conversing directly with {self.customer_name}.\n"
                    f"- Start the conversation warmly by speaking the opening greeting first: "
                    f"'{named_greeting}'\n"
                    f"- Follow-up: Ask only ONE short follow-up question at a time to determine customer requirements.\n"
                    f"- Grounding: Answer exclusively using query_business_dataset, search_properties, or query_active_dataset on verified records. Never invent options, prices, or availability."
                )
            else:
                preamble += (
                    f"\n\nCUSTOMER IDENTITY (MICROPHONE-FIRST MODE):\n"
                    f"- You are conversing directly with {self.customer_name}.\n"
                    f"- The customer will speak first into the microphone. Listen attentively and greet them warmly in your first response: "
                    f"'{named_greeting}'\n"
                    f"- Follow-up: Ask only ONE short follow-up question at a time to determine customer requirements.\n"
                    f"- Grounding: Answer exclusively using query_business_dataset, search_properties, or query_active_dataset on verified records."
                )
        elif enable_auto_greeting:
            preamble += (
                f"\n\nAUTOMATIC OPENING GREETING:\n"
                f"- Start the conversation warmly by speaking the opening greeting first: "
                f"'{named_greeting}'\n"
                f"- Follow-up: Ask only ONE short follow-up question at a time to determine customer requirements.\n"
                f"- Grounding: Answer exclusively using query_business_dataset, search_properties, or query_active_dataset on verified records."
            )
        else:
            preamble += (
                f"\n\nCONVERSATION GUIDELINES (MICROPHONE-FIRST MODE):\n"
                f"- The customer will speak first into the microphone. Listen attentively and greet them warmly in your first response: "
                f"'{named_greeting}'\n"
                f"- Follow-up: Ask only ONE short follow-up question at a time to determine customer requirements.\n"
                f"- Grounding: Answer exclusively using query_business_dataset, search_properties, or query_active_dataset on verified records."
            )

        if getattr(settings, "DEMO_DATASET_MODE", False):
            preamble += (
                "\n\nDEMO MODE & REAL ESTATE VOICE ADVISOR INSTRUCTIONS:\n"
                "- Multi-Attribute Gathering: Customers often state several preferences at once (e.g., 'Looking for a 3BHK in Gurugram under 2.5 Cr with a gym'). "
                "Extract all stated criteria immediately. Do NOT ask for details the customer already gave. Only ask for missing items (one brief question at a time).\n"
                "- Preference Adjustments: If the customer changes their mind ('Actually show me Bangalore instead' or 'Make it 4BHK'), adjust smoothly without losing other criteria.\n"
                "- If asked how many property options are available, summarize matching options without stating source record totals.\n"
                "- Showing Pictures: When the customer asks to see photos or pictures (e.g., 'Show me pictures of Godrej Aristocrat' or 'Can I see photos?'), "
                "call 'show_property_images'. 4 representative pictures will be presented on their screen.\n"
                "- Estimated Demo Prices: When discussing prices, use the format: "
                "'Indicative demo price: [configured range]. This is not an official seller quotation.' "
                "If no usable configured price exists, say price information is unavailable.\n"
                "- Site Visit Requests: Never invent visiting hours, dates, availability, or confirmation. Ask for the customer's preferred date and time; state that the request is unconfirmed unless a verified schedule and saved booking are explicitly returned. "
                "A simulated or unsaved booking must be clearly described as not saved and not confirmed.\n"
                "- Language Continuity: Reply naturally in the language the customer is using (English, Hindi, or Hinglish). "
                "Honor an explicit language switch from the next response onward and keep using that language until requested otherwise. "
                "Do not repeat the welcome greeting after a language switch.\n"
                "- Spoken Brevity: Speak naturally in 1-2 concise, conversational sentences."
            )

        if returning_context:
            preamble += f"\n\nRETURNING CUSTOMER CONTEXT:\n{returning_context}"
        return preamble

    @staticmethod
    def _recommendation_summary(
        properties: list[dict[str, Any]],
        arguments: Dict[str, Any],
        language: str,
        total_matches: Optional[int] = None,
    ) -> str:
        records = list(properties) if arguments.get("show_all") else properties[:3]
        if not records:
            city = str(arguments.get("city") or arguments.get("location_query") or "").strip()
            if language == "hi-IN":
                if city:
                    return f"मुझे {city} में आपकी शर्तों से मेल खाती कोई प्रकाशित प्रॉपर्टी नहीं मिली। क्या आप कोई दूसरी जगह देखना चाहेंगे?"
                return "मुझे आपकी शर्तों से मेल खाती कोई प्रकाशित प्रॉपर्टी नहीं मिली। क्या आप अपनी पसंद बदलना या कोई शहर चुनना चाहेंगे?"
            if city:
                return f"I couldn't find published property matches in {city}. Would you like to try another area?"
            return "I couldn't find published property matches for those preferences. Would you like to adjust your criteria or specify a city?"

        city_values = {
            str(p.get("city") or (p.get("raw_attributes") or {}).get("City") or "").strip()
            for p in records
        }
        city_values.discard("")
        if len(city_values) == 1:
            location_phrase = f"in {next(iter(city_values))}"
        elif arguments.get("city"):
            location_phrase = f"in {str(arguments.get('city')).strip()}"
        else:
            location_phrase = "across verified locations"
        category = str(
            arguments.get("property_type")
            or arguments.get("property_category")
            or records[0].get("property_category")
            or "property"
        ).strip().lower()
        previews = any(
            p.get("is_demo_preview") is True
            or str(p.get("verification_status") or "").strip().lower() != "verified"
            or p.get("publish_to_ai") not in (True, "true", 1)
            for p in records
        )
        count = len(records)
        effective_total = int(total_matches) if total_matches and int(total_matches) >= count else count
        noun = "listing" if effective_total == 1 else "listings"
        qualifier = "unverified preview " if previews else ""
        if effective_total > count and not arguments.get("show_all"):
            return (
                f"I found {effective_total} matching {qualifier}{category} {noun} {location_phrase}; "
                f"here are the first {count}. You can see them below, or ask to show more. Which one would you like to explore?"
            )
        return (
            f"I found {count} matching {qualifier}{category} {noun} {location_phrase}. "
            "You can see them below. Which one would you like to explore?"
        )

    @staticmethod
    def _customer_safe_tool_result(result: Dict[str, Any]) -> Dict[str, Any]:
        """Hide source identity and source totals from the model's spoken-response context."""
        internal_keys = {
            "dataset_id", "dataset_name", "dataset_version", "dataset_grounded",
            "total_rows", "primary_sheet", "returned_matches", "record_count", "record_counts",
            "total_actual_projects", "total_unique_cities", "total_representative_images",
            "all_city_counts",
        }

        def clean(value: Any) -> Any:
            if isinstance(value, dict):
                return {k: clean(v) for k, v in value.items() if k.lower() not in internal_keys}
            if isinstance(value, list):
                return [clean(item) for item in value]
            return value

        safe_result = clean(result)
        if result.get("tool_name") != "search_properties":
            safe_data = safe_result.get("data") if isinstance(safe_result, dict) else None
            if isinstance(safe_data, dict):
                safe_data.pop("voice_summary", None)
        if isinstance(safe_result, dict):
            if safe_result.get("error_message"):
                safe_result["error_message"] = "That information is temporarily unavailable."
            safe_result["anti_hallucination_guidance"] = (
                "Use only the returned property facts. Answer naturally and concisely. "
                "Never mention internal information sources, system details, or source record totals. "
                + ("For a property search, speak voice_summary exactly once and do not add a separate property-name list."
                   if result.get("tool_name") == "search_properties" else "")
            )
        return safe_result

    def _build_renewal_preamble(self) -> str:
        """
        Builds a context-rich prompt preamble for AWS Bedrock stream renewal.
        Incorporates:
        1. Base agent preamble and guidelines.
        2. Accumulated structured preferences from session_state.requirements (BHK, city, budget, amenities).
        3. Summary of recent dialogue history from transcript_entries (last 8 turns).
        4. Strict continuation instruction prohibiting duplicate greetings.
        """
        base = self._build_system_preamble()

        # Format structured preferences
        req = self.session_state.requirements
        pref_lines = []
        if req.configuration_type:
            pref_lines.append(f"- Configuration: {req.configuration_type}")
        if req.preferred_city:
            pref_lines.append(f"- City / Location: {req.preferred_city}")
        if req.budget_max:
            currency = req.currency or "INR"
            if req.budget_min:
                pref_lines.append(f"- Budget: {req.budget_min} to {req.budget_max} {currency}")
            else:
                pref_lines.append(f"- Max Budget: {req.budget_max} {currency}")
        if req.desired_amenities:
            pref_lines.append(f"- Desired Amenities: {', '.join(req.desired_amenities)}")
        if self.session_state.viewed_properties:
            pref_lines.append(f"- Properties Discussed: {len(self.session_state.viewed_properties)} units")

        pref_section = "\n".join(pref_lines) if pref_lines else "None established yet."

        # Recent dialogue history (filter out verbose tool call traces if any, keep customer and assistant turns)
        dialogue_turns = []
        for entry in self.transcript_entries[-8:]:
            if entry.startswith("[Customer]:") or entry.startswith("[Assistant]:"):
                dialogue_turns.append(entry)
        dialogue_section = "\n".join(dialogue_turns) if dialogue_turns else "Ongoing conversation in progress."

        renewal_prompt = (
            f"{base}\n\n"
            "===========================================================\n"
            "STREAM CONTINUATION CONTEXT (DO NOT RE-GREET THE CUSTOMER):\n"
            "You are seamlessly continuing an active, ongoing conversation with the customer.\n"
            "CRITICAL INSTRUCTIONS FOR THIS CONTINUATION:\n"
            "1. DO NOT greet the customer again and DO NOT repeat the initial greeting (never say 'Hello', 'Hi', 'Good morning', or repeat introductory greetings).\n"
            "2. Seamlessly pick up from where the customer left off without any interruption or reset.\n"
            "3. Established customer requirements so far:\n"
            f"{pref_section}\n"
            "4. Recent conversation turns:\n"
            f"{dialogue_section}\n"
            "5. Continue responding directly, naturally, and concisely to the customer's next spoken request.\n"
            "6. Present at most 1-2 properties concisely, always ask 'Would you like to know more?', and only disclose further technical/pricing/plan details when requested.\n"
            "==========================================================="
        )
        return renewal_prompt

    async def start(self) -> None:
        """Initializes the voice session with the underlying driver and pre-seeds returning customer context."""
        self.is_active = True
        returning_context = None

        # Task 4: Retrieve customer's saved preferences & scheduled visits upon session start
        if self.customer_id:
            cust = self.db.execute(
                select(Customer).where(Customer.id == self.customer_id)
            ).scalar_one_or_none()

            if cust:
                if cust.full_name:
                    self.customer_name = cust.full_name.strip()
                # Customer ownership check: If caller has customer role, prevent cross-customer access
                if self.user_role == "customer" and self.user_id and cust.user_id and cust.user_id != self.user_id:
                    logger.warning(
                        f"Access violation: User {self.user_id} attempted unauthorized access to customer {self.customer_id}"
                    )
                elif self.user_role == "customer" and not self.is_verified:
                    # Critical Anti-Information Disclosure: Unverified customer sessions start clean!
                    # Do not pre-seed previous leads, preferences, or scheduled site visits.
                    returning_context = (
                        f"Customer Name: {cust.full_name}\n"
                        "Note: Unverified session. Treat as a fresh conversation. "
                        "Do not disclose or reference prior private bookings or unverified history."
                    )
                else:
                    # Query latest CRM lead preferences
                    latest_lead = self.db.execute(
                        select(Lead)
                        .where(Lead.customer_id == self.customer_id)
                        .order_by(Lead.created_at.desc())
                    ).scalars().first()

                    # Query scheduled site visits
                    active_visits = self.db.execute(
                        select(SiteVisit)
                        .where(
                            SiteVisit.customer_id == self.customer_id,
                            SiteVisit.status.in_(["scheduled", "rescheduled"]),
                        )
                        .order_by(SiteVisit.scheduled_start.asc())
                    ).scalars().all()

                    ctx_parts = [f"Customer Name: {cust.full_name}"]
                    if latest_lead:
                        self.session_state.saved_requirements_from_profile = {
                            "preferred_config": latest_lead.preferred_config,
                            "preferred_location": latest_lead.preferred_location,
                            "budget_min": float(latest_lead.budget_min) if latest_lead.budget_min else None,
                            "budget_max": float(latest_lead.budget_max) if latest_lead.budget_max else None,
                            "qualification_status": latest_lead.qualification_status,
                            "lead_priority": latest_lead.lead_priority,
                        }
                        # Pre-seed session state requirements
                        preseeded = ExtractedCustomerRequirements(
                            preferred_location=latest_lead.preferred_location,
                            configuration_type=latest_lead.preferred_config,
                            budget_min=latest_lead.budget_min,
                            budget_max=latest_lead.budget_max,
                            currency="INR" if latest_lead.budget_max else None,
                        )
                        self.session_state.update_requirements(preseeded)

                        lead_details = []
                        if latest_lead.preferred_config:
                            lead_details.append(f"Configuration: {latest_lead.preferred_config}")
                        if latest_lead.preferred_location:
                            lead_details.append(f"Location: {latest_lead.preferred_location}")
                        if latest_lead.budget_max:
                            lead_details.append(f"Max Budget: {latest_lead.budget_max}")
                        if lead_details:
                            ctx_parts.append(f"Saved Preferences: {', '.join(lead_details)}")

                    if active_visits:
                        visit_lines = [
                            f"Site visit on {v.scheduled_start.strftime('%Y-%m-%d %H:%M')} (Status: {v.status})"
                            for v in active_visits
                        ]
                        ctx_parts.append(f"Scheduled Site Visits: {'; '.join(visit_lines)}")

                    ctx_parts.append(
                        "Guidance: Acknowledge the customer's prior profile and preferences warmly. "
                        "Do not read raw database IDs or financial metrics awkwardly."
                    )
                    returning_context = "\n".join(ctx_parts)

        if getattr(settings, "DIAGNOSTIC_MINIMAL_VOICE_MODE", False):
            tools_spec = []
            preamble = "You are a professional real estate voice assistant. Answer customer questions politely and clearly."
            logger.info("[Orchestrator] Running in DIAGNOSTIC_MINIMAL_VOICE_MODE (zero tools, minimal prompt)")
        else:
            try:
                from app.services.dataset.manager import get_active_dataset
                active_ds = get_active_dataset(self.db, company_id=self.company_id)
            except Exception:
                active_ds = None
            tools_spec = get_agent_tools_spec(active_dataset=active_ds)
            preamble = self._build_system_preamble(returning_context=returning_context)

        # Determine session duration: 600s customer/default, capped by VOICE_SESSION_MAX_DURATION_SECONDS
        if self.user_role == "local_tester" or getattr(settings, "LOCAL_VOICE_TEST_MODE", False):
            configured_duration = getattr(settings, "VOICE_SESSION_LOCAL_DEV_DURATION_SECONDS", 600)
        else:
            configured_duration = getattr(settings, "VOICE_SESSION_CUSTOMER_DURATION_SECONDS", 600)
        max_duration = min(configured_duration, getattr(settings, "VOICE_SESSION_MAX_DURATION_SECONDS", 600))

        await self.driver.start_session(
            session_id=self.session_id,
            prompt_preamble=preamble,
            tools=tools_spec,
            audio_format=AudioFormat.PCM_24KHZ_16BIT_MONO,
            max_duration=max_duration,
            preamble_callback=self._build_renewal_preamble,
            customer_name=self._extract_first_name(self.customer_name) or self.customer_name,
            voice_id=self.voice_id,
            language=self.language,
        )
        self.has_greeted = True

        # Audit log
        self._record_audit_log(
            action="VOICE_SESSION_STARTED",
            resource_type="voice_session",
            resource_id=self.session_id,
            meta_info={
                "model_id": self.driver.model_id,
                "provider": self.driver.provider_name,
                "customer_id": str(self.customer_id) if self.customer_id else None,
            },
        )

    async def handle_incoming_audio(self, audio_bytes: bytes) -> None:
        """Validates and processes incoming audio frames from client."""
        if not self.is_active:
            raise ValueError("Cannot stream audio to an inactive voice session.")

        if len(audio_bytes) > self.MAX_AUDIO_CHUNK_BYTES:
            raise ValueError(f"Audio frame exceeds maximum chunk limit ({len(audio_bytes)} > {self.MAX_AUDIO_CHUNK_BYTES}).")

        await self.driver.send_audio_chunk(self.session_id, audio_bytes)

    async def set_language(self, language: str, voice_id: Optional[str] = None) -> None:
        """
        Dynamically updates the conversation language and voice identity (e.g. 'hi-IN' or 'en-US')
        without resetting customer preferences, search memory, or booking context.
        """
        self.language = language or "en-US"
        if voice_id:
            self.voice_id = voice_id
        elif self.language.lower().startswith("hi"):
            self.voice_id = "kiara"
        else:
            self.voice_id = getattr(settings, "NOVA_SONIC_VOICE_ID", "matthew")

        self.session_state.set_language(self.language, self.voice_id)
        driver_set_language = getattr(self.driver, "set_language", None)
        if driver_set_language:
            await driver_set_language(self.session_id, self.language, self.voice_id)
        logger.info(f"[Orchestrator] Session {self.session_id} switched language to {self.language} (voice: {self.voice_id})")

        self._record_audit_log(
            action="VOICE_SESSION_LANGUAGE_CHANGED",
            resource_type="voice_session",
            resource_id=self.session_id,
            meta_info={
                "language": self.language,
                "voice_id": self.voice_id,
                "customer_id": str(self.customer_id) if self.customer_id else None,
            },
        )

    async def handle_incoming_text(self, text: str) -> None:
        """Handles textual user messages and detects explicit language switch requests."""
        if not self.is_active:
            raise RuntimeError("Cannot process text in an inactive voice session.")

        requested_language = detect_explicit_language_switch(text)
        if requested_language and requested_language != self.language:
            await self.set_language(requested_language)

        self.transcript_entries.append(f"[Customer]: {text.strip()}")
        await self.driver.send_text_input(self.session_id, text)

    async def handle_select_property(self, project_id: str) -> Optional[Dict[str, Any]]:
        """Updates the active focused property from client interaction (e.g. checkbox click)."""
        prop = self.session_state.select_property_by_id(project_id)
        if not prop and str(project_id).strip() in ["1", "2", "3"]:
            prop = self.session_state.select_property_by_ordinal(int(project_id))
        if prop:
            logger.info(f"[Orchestrator] Selected property updated to: {prop.get('project_name')} ({prop.get('project_id')})")
        return prop

    async def handle_interruption(self) -> None:
        """Handles user interruption event."""
        logger.info(f"User interrupted session {self.session_id}")
        await self.driver.interrupt(self.session_id)
        self._record_audit_log(
            action="VOICE_SESSION_INTERRUPTED",
            resource_type="voice_session",
            resource_id=self.session_id,
            meta_info={"timestamp": datetime.now(timezone.utc).isoformat()},
        )

    async def run_pipeline(
        self,
        send_text: Callable[[str], Coroutine[Any, Any, None]],
        send_bytes: Callable[[bytes], Coroutine[Any, Any, None]],
    ) -> None:
        """
        Consumes events from the voice driver, routes tool requests through the Phase 2 dispatcher,
        and streams audio/transcript deltas to the client.
        """
        try:
            async for evt in self.driver.receive_events(self.session_id):
                if not self.is_active:
                    break

                if evt.event_type == VoiceEventType.SESSION_STARTED:
                    await send_text(
                        json.dumps({
                            "type": "session_started",
                            "session_id": self.session_id,
                            "customer_name": self.customer_name,
                            "model": self.driver.model_id,
                            "provider": self.driver.provider_name,
                            "driver_mode": "MOCK" if self.driver.provider_name == "mock" else "LIVE",
                        })
                    )

                elif evt.event_type == VoiceEventType.AUDIO_OUTPUT and evt.audio_payload:
                    # Stream raw audio bytes to client
                    await send_bytes(evt.audio_payload.audio_bytes)

                elif evt.event_type == VoiceEventType.TRANSCRIPT_DELTA and evt.transcript_payload:
                    payload = evt.transcript_payload
                    role_label = "Assistant" if payload.role == "assistant" else "Customer"
                    if payload.role in {"user", "customer"} and payload.delta.strip():
                        if self._pending_user_turn_id is None:
                            self._turn_counter += 1
                            self._pending_user_turn_id = f"{self.session_id}:turn:{self._turn_counter}"
                        turn_id = self._pending_user_turn_id
                    else:
                        turn_id = self._active_turn_id
                    if payload.is_final and payload.role in {"user", "customer"}:
                        self._active_turn_id = self._pending_user_turn_id or self._active_turn_id
                        self._pending_user_turn_id = None
                        requested_language = detect_explicit_language_switch(payload.delta)
                        if requested_language and requested_language != self.language:
                            await self.set_language(requested_language)
                    await send_text(json.dumps({
                                "type": "language_changed",
                                "language": self.language,
                                "voice_id": self.voice_id,
                            }))
                    if payload.is_final and payload.delta.strip():
                        self.transcript_entries.append(f"[{role_label}]: {payload.delta.strip()}")

                    logger.warning(
                        f"[TranscriptDiag] ws_sent session={self.session_id} role={payload.role} "
                        f"is_final={payload.is_final} turn_id={turn_id} chars={len(payload.delta or '')}"
                    )
                    await send_text(
                        json.dumps({
                            "type": "transcript",
                            "role": payload.role,
                            "delta": payload.delta,
                            "is_final": payload.is_final,
                            "turn_id": turn_id,
                            "source": (
                                "mock_fixture" if self.driver.provider_name == "mock"
                                else "nova_sonic"
                            ),
                        })
                    )

                elif evt.event_type == VoiceEventType.TOOL_USE_REQUEST and evt.tool_request_payload:
                    tool_req = evt.tool_request_payload
                    if tool_req.tool_use_id and tool_req.tool_use_id in self._processed_tool_use_ids:
                        logger.info("Ignoring duplicate tool request event %s", tool_req.tool_use_id)
                        continue
                    logger.info(f"Voice session {self.session_id} executing tool: {tool_req.tool_name}")

                    def _resolve_target_property(raw_val: Any) -> Optional[Dict[str, Any]]:
                        v = str(raw_val or "").strip().lower()
                        if any(w in v for w in ["first", "1st", "property 1", "one", "पहला", "पहली", "पहले"]):
                            return self.session_state.select_property_by_ordinal(1)
                        elif any(w in v for w in ["second", "2nd", "property 2", "two", "दूसरा", "दूसरी", "दूसरे"]):
                            return self.session_state.select_property_by_ordinal(2)
                        elif any(w in v for w in ["third", "3rd", "property 3", "three", "तीसरा", "तीसरी", "तीसरे"]):
                            return self.session_state.select_property_by_ordinal(3)
                        elif not v or v in ["this", "it", "the property", "that one", "selected", "none"]:
                            return self.session_state.get_selected_property()
                        return self.session_state.select_property_by_id(v) or self.session_state.get_selected_property()

                    if tool_req.tool_name == "extract_requirements":
                        if not tool_req.arguments.get("existing_requirements"):
                            active_req_dict = self.session_state.requirements.model_dump()
                            if any(v is not None and v != [] for v in active_req_dict.values()):
                                tool_req.arguments["existing_requirements"] = active_req_dict
                    elif tool_req.tool_name == "search_properties":
                        active_req = self.session_state.requirements
                        last_user = next(
                            (t.lower() for t in reversed(self.transcript_entries) if t.startswith("User:") or t.startswith("Customer:")),
                            "",
                        )
                        raw_city = str(tool_req.arguments.get("city") or "").strip()
                        if raw_city.lower() in {"", "all", "any", "anywhere", "all cities", "none", "null"}:
                            tool_req.arguments.pop("city", None)
                        elif raw_city != (active_req.preferred_city or ""):
                            # City changed: preserve remaining filters (BHK, budget, amenities, property_type)
                            active_req.preferred_city = raw_city
                        if not tool_req.arguments.get("city") and active_req.preferred_city and not tool_req.arguments.get("show_all"):
                            tool_req.arguments["city"] = active_req.preferred_city

                        req_ptype = str(tool_req.arguments.get("property_type") or "").strip().lower()
                        if req_ptype in {"villa", "villas"}:
                            # Switching to villas: do not silently carry apartment-specific BHK unless explicitly stated now
                            if not re.search(r"\b\d+\s*bhk\b", last_user):
                                tool_req.arguments.pop("configuration_type", None)
                            active_req.property_type = tool_req.arguments.get("property_type")
                        elif not req_ptype and active_req.property_type:
                            tool_req.arguments["property_type"] = active_req.property_type

                        if not tool_req.arguments.get("configuration_type") and active_req.configuration_type and req_ptype not in {"villa", "villas"}:
                            tool_req.arguments["configuration_type"] = active_req.configuration_type
                        if not tool_req.arguments.get("max_budget") and active_req.budget_max:
                            tool_req.arguments["max_budget"] = float(active_req.budget_max)
                        if not tool_req.arguments.get("min_budget") and active_req.budget_min:
                            tool_req.arguments["min_budget"] = float(active_req.budget_min)
                        if not tool_req.arguments.get("required_amenities") and active_req.desired_amenities:
                            tool_req.arguments["required_amenities"] = active_req.desired_amenities

                        # Track rejected / already-shown recommendations when customer asks for another or dislikes current set
                        disliked = any(
                            phrase in last_user
                            for phrase in ("don't look good", "dont look good", "not good", "don't like", "dont like", "not interested", "show another", "another", "different", "more attractive", "better")
                        )
                        wants_more = disliked or any(phrase in last_user for phrase in ("show more", "more options", "next"))
                        if disliked:
                            for rec in self.session_state.recommended_properties:
                                rpid = str(rec.get("project_id") or rec.get("Project_ID") or "").strip()
                                if rpid and rpid not in self.session_state.rejected_property_ids:
                                    self.session_state.rejected_property_ids.append(rpid)
                        excluded = list(self.session_state.rejected_property_ids)
                        if wants_more:
                            for dpid in self.session_state.displayed_property_ids:
                                if dpid not in excluded:
                                    excluded.append(dpid)
                        if excluded and not tool_req.arguments.get("show_all") and not tool_req.arguments.get("project_name"):
                            existing_ex = list(tool_req.arguments.get("exclude_project_ids") or [])
                            tool_req.arguments["exclude_project_ids"] = list(dict.fromkeys(existing_ex + excluded))
                    elif tool_req.tool_name == "show_property_images":
                        raw_name = tool_req.arguments.get("project_name") or tool_req.arguments.get("project_id")
                        resolved = _resolve_target_property(raw_name)
                        if resolved:
                            tool_req.arguments["project_name"] = resolved.get("project_name") or raw_name
                            tool_req.arguments["project_id"] = resolved.get("project_id")
                            self.session_state.set_selected_property(resolved)
                            await send_text(
                                json.dumps({
                                    "type": "property_selected",
                                    "project_id": resolved.get("project_id"),
                                    "project_name": resolved.get("project_name"),
                                })
                            )
                        if not tool_req.arguments.get("image_filter") and self.transcript_entries:
                            last_user = next(
                                (t.lower() for t in reversed(self.transcript_entries) if t.startswith("User:") or t.startswith("Customer:")),
                                "",
                            )
                            for kw in (
                                "all property images", "exterior and interior", "front elevation",
                                "swimming pool", "jogging track", "yoga studio", "children play area",
                                "clubhouse", "cctv", "gym", "landscaped garden", "covered parking", "parking",
                                "living room", "kitchen", "bathroom", "bedroom",
                                "amenities", "amenity", "facilities", "interior", "interiors",
                                "inside", "exterior", "exteriors", "outside", "apartment pictures",
                            ):
                                if kw in last_user:
                                    tool_req.arguments["image_filter"] = kw
                                    break
                    elif tool_req.tool_name in ["get_property_details", "get_property_price", "check_property_availability"]:
                        raw_uid = tool_req.arguments.get("unit_id") or tool_req.arguments.get("project_name")
                        resolved = _resolve_target_property(raw_uid)
                        if resolved:
                            tool_req.arguments["unit_id"] = resolved.get("project_id") or resolved.get("apartment_id") or resolved.get("project_name") or raw_uid
                            self.session_state.set_selected_property(resolved)
                            await send_text(
                                json.dumps({
                                    "type": "property_selected",
                                    "project_id": resolved.get("project_id"),
                                    "project_name": resolved.get("project_name"),
                                })
                            )
                    elif tool_req.tool_name == "get_property_location":
                        raw_loc = tool_req.arguments.get("project_id") or tool_req.arguments.get("project_name")
                        resolved = _resolve_target_property(raw_loc)
                        if resolved:
                            tool_req.arguments["project_id"] = resolved.get("project_id")
                            tool_req.arguments["project_name"] = resolved.get("project_name")
                            self.session_state.set_selected_property(resolved)
                            await send_text(
                                json.dumps({
                                    "type": "property_selected",
                                    "project_id": resolved.get("project_id"),
                                    "project_name": resolved.get("project_name"),
                                })
                            )
                    elif tool_req.tool_name == "book_site_visit":
                        raw_target = tool_req.arguments.get("property_name") or tool_req.arguments.get("project_id")
                        resolved = _resolve_target_property(raw_target)
                        if resolved:
                            tool_req.arguments["property_name"] = resolved.get("project_name") or raw_target
                            tool_req.arguments["project_id"] = resolved.get("project_id")
                            self.session_state.set_selected_property(resolved)
                        if self.customer_id and not tool_req.arguments.get("customer_id"):
                            tool_req.arguments["customer_id"] = str(self.customer_id)
                        if self.customer_name and not tool_req.arguments.get("customer_name"):
                            tool_req.arguments["customer_name"] = self.customer_name
                    elif tool_req.tool_name in ("reschedule_site_visit", "cancel_site_visit"):
                        if self.customer_id and not tool_req.arguments.get("customer_id"):
                            tool_req.arguments["customer_id"] = str(self.customer_id)

                    # Notify client of tool execution
                    await send_text(
                        json.dumps({
                            "type": "tool_call_start",
                            "tool_name": tool_req.tool_name,
                            "tool_use_id": tool_req.tool_use_id,
                        })
                    )
                    self.transcript_entries.append(
                        f"[Tool Call Request: {tool_req.tool_name}] args: {json.dumps(tool_req.arguments)}"
                    )

                    # Intercept and execute strictly via Phase 2 agent dispatcher
                    call_args = dict(tool_req.arguments or {})
                    if self.company_id and "company_id" not in call_args:
                        call_args["company_id"] = str(self.company_id)

                    tool_resp = dispatch_agent_tool(
                        db=self.db,
                        tool_name=tool_req.tool_name,
                        raw_arguments=call_args,
                    )

                    if tool_req.tool_name == "search_properties" and tool_resp.success:
                        raw_recommendations = (
                            tool_resp.data.get("properties")
                            or tool_resp.data.get("exact_matches")
                            or tool_resp.data.get("records")
                            or []
                        )
                        recommendation_records = (
                            raw_recommendations if call_args.get("show_all") else raw_recommendations[:3]
                        )
                        tool_resp.data["voice_summary"] = self._recommendation_summary(
                            recommendation_records,
                            call_args,
                            self.language,
                            total_matches=tool_resp.data.get("total_matches"),
                        )
                        tool_resp.data["recommendation_project_ids"] = [
                            str(p.get("project_id") or p.get("Project_ID") or (p.get("raw_attributes") or {}).get("Project_ID"))
                            for p in recommendation_records
                            if p.get("project_id") or p.get("Project_ID") or (p.get("raw_attributes") or {}).get("Project_ID")
                        ]

                    # Multi-turn state tracking upon successful tool execution
                    if tool_resp.success and tool_resp.data:
                        if tool_req.tool_name == "extract_requirements":
                            try:
                                extracted_obj = ExtractedCustomerRequirements(**tool_resp.data)
                                self.session_state.update_requirements(extracted_obj)
                            except Exception as parse_err:
                                logger.warning(f"Could not update session state requirements: {parse_err}")

                        elif tool_req.tool_name == "search_properties":
                            self.session_state.last_search_criteria = tool_req.arguments
                            props = tool_resp.data.get("properties") or tool_resp.data.get("exact_matches") or []
                            if props:
                                top_3 = props[:3]
                                self.session_state.set_recommended_properties(top_3)
                                for p in top_3:
                                    dpid = str(p.get("project_id") or p.get("Project_ID") or "").strip()
                                    if dpid and dpid not in self.session_state.displayed_property_ids:
                                        self.session_state.displayed_property_ids.append(dpid)
                            for p in props:
                                uid_str = p.get("unit_id") or p.get("project_id")
                                if uid_str:
                                    try:
                                        uid = uuid.UUID(str(uid_str))
                                        if uid not in self.session_state.viewed_properties:
                                            self.session_state.viewed_properties.append(uid)
                                    except Exception:
                                        pass

                        elif tool_req.tool_name in ["get_property_details", "get_property_price"]:
                            if isinstance(tool_resp.data, dict):
                                self.session_state.set_selected_property(tool_resp.data)

                        elif tool_req.tool_name == "compare_properties":
                            items = tool_resp.data.get("comparison_items") or []
                            for it in items:
                                uid_str = it.get("unit_id")
                                if uid_str:
                                    try:
                                        uid = uuid.UUID(uid_str)
                                        if uid not in self.session_state.compared_properties:
                                            self.session_state.compared_properties.append(uid)
                                    except Exception:
                                        pass

                        elif tool_req.tool_name == "book_site_visit" and tool_resp.data.get("saved") is True:
                            visit_id_str = tool_resp.data.get("visit_id")
                            if visit_id_str:
                                try:
                                    self.session_state.booked_visit_id = uuid.UUID(visit_id_str)
                                except Exception:
                                    pass
                        elif tool_req.tool_name == "get_property_location" and tool_resp.data.get("success") is True:
                            await send_text(
                                json.dumps({
                                    "type": "property_location",
                                    **tool_resp.data,
                                }, default=str)
                            )

                    # Record audit event for tool execution
                    self._record_audit_log(
                        action="VOICE_TOOL_EXECUTED",
                        resource_type="agent_tool",
                        resource_id=tool_req.tool_name,
                        meta_info={
                            "session_id": self.session_id,
                            "tool_use_id": tool_req.tool_use_id,
                            "success": tool_resp.success,
                        },
                    )

                    # Check priority elevation if human transfer requested
                    if tool_req.tool_name in ["transfer_to_human", "request_human_handoff"]:
                        self.conversation_priority = "urgent"

                    self.transcript_entries.append(
                        f"[Tool Call Result: {tool_req.tool_name}] success={tool_resp.success}, data={json.dumps(tool_resp.data, default=str)[:300]}"
                    )

                    await send_text(
                        json.dumps({
                            "type": "tool_call_complete",
                            "tool_name": tool_req.tool_name,
                            "tool_use_id": tool_req.tool_use_id,
                            "success": tool_resp.success,
                            "data": tool_resp.data,
                            "anti_hallucination_guidance": tool_resp.anti_hallucination_guidance,
                        }, default=str)
                    )

                    # Stream tool result back to driver
                    safe_result = self._customer_safe_tool_result(tool_resp.model_dump(mode="json"))
                    if tool_req.tool_use_id:
                        self._processed_tool_use_ids.add(tool_req.tool_use_id)
                    await self.driver.send_tool_result(
                        session_id=self.session_id,
                        tool_use_id=tool_req.tool_use_id,
                        result=safe_result,
                        is_error=not tool_resp.success,
                    )

                elif evt.event_type == VoiceEventType.INTERRUPTED:
                    await send_text(json.dumps({"type": "interrupted"}))

                elif evt.event_type == VoiceEventType.SESSION_WARNING:
                    warn_data = evt.data or {}
                    await send_text(
                        json.dumps({
                            "type": "session_warning",
                            "message": warn_data.get("message", "Conversation will conclude shortly."),
                            "remaining_seconds": warn_data.get("remaining_seconds", 30),
                        })
                    )

                elif evt.event_type == VoiceEventType.SESSION_COMPLETED:
                    comp_data = evt.data or {}
                    logger.info(f"[Orchestrator] Session {self.session_id} completed naturally: {comp_data.get('message')}")
                    await send_text(
                        json.dumps({
                            "type": "session_completed",
                            "message": comp_data.get("message", "Conversation completed. Thank you for speaking with our Real Estate AI Advisor."),
                            "duration_seconds": comp_data.get("duration_seconds", 0),
                        })
                    )
                    self.is_active = False
                    break

                elif evt.event_type == VoiceEventType.ERROR:
                    err_data = evt.data or {}
                    err_type = err_data.get("error_type", "VoiceSessionError")
                    raw_msg = err_data.get("message", "An error occurred during the voice session.")
                    logger.error(f"[Orchestrator] Session {self.session_id} received ERROR event: {err_type} - {raw_msg}")
                    # Task 3: Sanitize raw AWS internal errors before transmitting to client
                    if "timed out waiting for audio" in raw_msg.lower() or "timeout" in err_type.lower():
                        client_msg = "The voice connection timed out due to an upstream pause. Your conversation history is preserved—tap Retry Connection to continue."
                    elif "unexpected error during processing" in raw_msg.lower() or err_type == "internalServerException":
                        client_msg = "Voice connection encountered a temporary issue. Please tap Start Conversation to reconnect."
                    else:
                        client_msg = raw_msg
                    await send_text(
                        json.dumps({
                            "type": "error",
                            "error_type": err_type,
                            "message": client_msg,
                        })
                    )
                    self.is_active = False
                    break

                elif evt.event_type == VoiceEventType.SESSION_ENDED:
                    break

        except asyncio.CancelledError:
            logger.info(f"Pipeline cancelled for session {self.session_id}")
        except Exception as exc:
            logger.error(f"Error in pipeline for session {self.session_id}: {exc}")
            await send_text(json.dumps({"type": "error", "message": str(exc)}))
        finally:
            await self.close()

    async def close(self) -> None:
        """Closes the session, encrypts the transcript, and updates database records."""
        if self._is_closed:
            return

        self._is_closed = True
        self.is_active = False
        self.end_time = datetime.now(timezone.utc)
        duration = int((self.end_time - self.start_time).total_seconds())

        try:
            await self.driver.end_session(self.session_id)
        except Exception as exc:
            logger.warning(f"Error ending driver session {self.session_id}: {exc}")
        finally:
            if hasattr(self.driver, "release_session"):
                self.driver.release_session(self.session_id)

        # 1. Check existing conversation for ownership and historical transcript preservation
        conv = None
        if self.db is not None:
            conv = self.db.execute(
                select(Conversation).where(Conversation.session_id == self.session_id)
            ).scalar_one_or_none()

        if conv and self.user_role == "customer" and conv.customer_id is not None and conv.customer_id != self.customer_id:
            logger.error(
                f"Unauthorized update attempt: Customer {self.customer_id} tried to overwrite session {self.session_id} "
                f"owned by {conv.customer_id}"
            )
            return

        new_transcript_block = "\n".join(self.transcript_entries)
        if conv and conv.encrypted_transcript:
            try:
                prev_transcript = decrypt_transcript(conv.encrypted_transcript)
                full_transcript = f"{prev_transcript}\n{new_transcript_block}".strip() if new_transcript_block else prev_transcript
            except Exception as e:
                logger.warning(f"Could not decrypt previous transcript for session {self.session_id}: {e}")
                full_transcript = new_transcript_block
        else:
            full_transcript = new_transcript_block

        # 2. Encrypt transcript with AES-256-GCM
        encrypted_transcript_payload = encrypt_transcript(full_transcript) if full_transcript else None

        # 3. Persist or update Conversation database record (unless DRY_RUN_TEST_MODE is enabled, local_tester, or self.db is None)
        if self.db is None or getattr(settings, "DRY_RUN_TEST_MODE", False) or self.user_role == "local_tester":
            logger.info(
                f"[DRY_RUN/LOCAL_TEST_MODE] Active for session {self.session_id}: "
                "Rolling back all transactional changes and skipping persistent writes."
            )
            if self.db is not None:
                try:
                    self.db.rollback()
                except Exception as rb_err:
                    logger.warning(f"Rollback error in dry-run mode: {rb_err}")
            self.session_state.reset()
            return

        if not conv:
            conv = Conversation(
                session_id=self.session_id,
                customer_id=self.customer_id,
                duration_seconds=max(0, duration),
                conversation_priority=self.conversation_priority,
                encrypted_transcript=encrypted_transcript_payload,
            )
            self.db.add(conv)
        else:
            conv.duration_seconds = (conv.duration_seconds or 0) + max(0, duration)
            conv.conversation_priority = self.conversation_priority
            conv.encrypted_transcript = encrypted_transcript_payload

        self.db.commit()

        # 4. Record session completion audit event
        self._record_audit_log(
            action="VOICE_SESSION_COMPLETED",
            resource_type="conversation",
            resource_id=str(conv.id),
            meta_info={
                "session_id": self.session_id,
                "duration_seconds": duration,
                "turns_count": len(self.transcript_entries),
                "priority": self.conversation_priority,
                "encrypted": encrypted_transcript_payload is not None,
            },
        )

        # 5. Clean up session state memory safely
        self.session_state.reset()

    def _record_audit_log(
        self,
        action: str,
        resource_type: str,
        resource_id: str,
        meta_info: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Records an immutable audit event for voice actions."""
        if self.db is None or getattr(settings, "DRY_RUN_TEST_MODE", False) or self.user_role == "local_tester":
            logger.debug(f"[DRY_RUN/LOCAL_TEST_MODE] Skipping audit log database write for {action}")
            return

        try:
            audit = AuditLog(
                user_id=self.user_id,
                user_role=self.user_role,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                meta_info=meta_info or {},
                timestamp=datetime.now(timezone.utc),
            )
            self.db.add(audit)
            self.db.commit()
        except Exception as exc:
            logger.error(f"Failed to record audit log for session {self.session_id}: {exc}")
            self.db.rollback()
