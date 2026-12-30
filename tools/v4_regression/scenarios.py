"""Frozen inventory of 500 distinct functional regression scenarios for V4 (Phase 04).

Categories (exact Phase 04 minimums):
  - English voice conversation:             100 (EN-001..EN-100)
  - Hindi voice conversation:               100 (HI-001..HI-100)
  - Hinglish conversation:                   50 (HL-001..HL-050)
  - Property search and conversation memory: 50 (PM-001..PM-050)
  - Appointment and site visit booking:      50 (BK-001..BK-050)
  - Authentication and OTP:                  30 (AU-001..AU-030)
  - Admin portal and database:               40 (AD-001..AD-040)
  - API, security and error recovery:        50 (AP-001..AP-050)
  - UI and PDF verification:                 30 (UP-001..UP-030)
Total: 500 distinct scenarios.
"""
from __future__ import annotations

from typing import Any, Dict, List

CITIES = [
    ("Chennai", "चेन्नई", "Chennai"),
    ("Bengaluru", "बेंगलुरु", "Bengaluru"),
    ("Hyderabad", "हैदराबाद", "Hyderabad"),
    ("Coimbatore", "कोयंबटूर", "Coimbatore"),
    ("Mumbai", "मुंबई", "Mumbai"),
    ("Pune", "पुणे", "Pune"),
    ("New Delhi", "नई दिल्ली", "New Delhi"),
]

AMENITIES = [
    ("covered car parking", "कवर्ड कार पार्किंग", "covered car parking"),
    ("swimming pool", "स्विमिंग पूल", "swimming pool"),
    ("gym", "जिम", "gym"),
    ("24x7 security", "24x7 सिक्योरिटी", "24x7 security"),
    ("clubhouse", "क्लबहाउस", "clubhouse"),
    ("garden", "गार्डन", "garden"),
    ("nearby schools", "नज़दीकी स्कूल", "nearby schools"),
    ("nearby hospitals", "नज़दीकी अस्पताल", "nearby hospitals"),
    ("metro transport", "मेट्रो या ट्रांसपोर्ट", "metro or transport"),
    ("children play area", "बच्चों का प्ले एरिया", "children play area"),
]


def _make(
    test_id: str,
    category: str,
    module: str,
    language: str,
    customer_input: str,
    english_translation: str,
    expected_intent: str,
    expected_behavior: str,
    *,
    hindi_input: str = "",
    roman_hindi: str = "",
    preconditions: str = "Isolated disposable DB; synthetic authenticated customer",
    expected_dataset_result: str = "Grounded in approved 200-property Excel dataset",
    exec_kind: str = "offline_ws_text",
    expected_any_keywords: List[str] | None = None,
    require_devanagari: bool = False,
) -> Dict[str, Any]:
    return {
        "test_id": test_id,
        "category": category,
        "module": module,
        "language": language,
        "preconditions": preconditions,
        "customer_input": customer_input,
        "hindi_input": hindi_input,
        "roman_hindi": roman_hindi,
        "english_translation": english_translation,
        "expected_intent": expected_intent,
        "expected_behavior": expected_behavior,
        "expected_dataset_result": expected_dataset_result,
        "exec_kind": exec_kind,
        "expected_any_keywords": expected_any_keywords or [],
        "require_devanagari": require_devanagari,
    }


def build_english_scenarios() -> List[Dict[str, Any]]:
    cat = "English voice conversation"
    mod = "English voice conversation"
    items: List[Dict[str, Any]] = []

    greetings = [
        ("Hello, good morning! Can you help me find a home?", "greeting"),
        ("Hi there, I am looking to buy a residential property.", "greeting"),
        ("Good afternoon, please tell me how you can assist me.", "greeting"),
        ("Good evening, I want to explore flats and villas.", "greeting"),
        ("Hey, can you guide me through your available properties?", "greeting"),
    ]
    for q, intent in greetings:
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, intent, "Respond politely in English and invite property criteria", expected_dataset_result="N/A"))

    # 7 cities x 3 BHKs = 21 apartment queries
    for city, _, _ in CITIES:
        for bhk in (2, 3, 4):
            q = f"I am looking for a {bhk} BHK apartment in {city}."
            items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, "property_search", f"Extract city={city}, bhk={bhk}, type=apartment and return grounded options", expected_dataset_result=f"Match Apartments/Mixed in {city} with {bhk} BHK"))

    # 7 cities x 2 villa queries = 14 villa queries
    for city, _, _ in CITIES:
        q1 = f"Show me luxury villas available in {city}."
        q2 = f"Do you have any 3 BHK or 4 BHK villa under 2 crores in {city}?"
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q1, q1, "villa_search", f"Search villa records in {city}", expected_dataset_result=f"Villas sheet records for {city}"))
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q2, q2, "villa_budget_search", f"Filter villas in {city} by budget <= 2 Cr", expected_dataset_result=f"Villas in {city} <= 200L"))

    # 12 budget & range queries
    budgets = [
        "My maximum budget is 60 lakhs.",
        "Can you show properties between 50 lakhs and 80 lakhs?",
        "I want an apartment under 75 lakhs in Chennai.",
        "Show me homes under 1 crore in Bengaluru.",
        "My budget is around 90 lakhs in Hyderabad.",
        "I can stretch my budget up to 1.5 crores in Mumbai.",
        "Do you have affordable flats below 45 lakhs in Coimbatore?",
        "Please find options between 1 crore and 1.8 crores in Pune.",
        "What is the starting price for 2 BHK apartments in New Delhi?",
        "Show me cheaper alternatives below my previous budget.",
        "Increase my budget limit to 1.2 crores.",
        "List the most budget-friendly residential properties you have.",
    ]
    for q in budgets:
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, "budget_filter", "Extract INR budget accurately and filter dataset"))

    # 10 amenity queries
    for am, _, _ in AMENITIES:
        q = f"Does the recommended property include {am}?"
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, "amenity_check", f"Check dataset for {am} without hallucinating"))

    # 10 nearby facilities & comparison queries
    comparisons = [
        "Compare the first and second properties by price.",
        "Which property is closer to a good hospital?",
        "Tell me about schools within 3 km of the first property.",
        "Is there a metro station or bus stop nearby?",
        "Compare amenities between the top two options in Chennai.",
        "Which of these projects has more open space or garden area?",
        "What is the price difference between the first two options?",
        "Tell me more about the first property you suggested.",
        "What about the second option in the list?",
        "Can you summarize the pros and cons of the top choice?",
    ]
    for q in comparisons:
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, "compare_or_followup", "Answer using active dataset and nearby facilities"))

    # 10 requirement changes
    changes = [
        "Actually, change my location from Chennai to Bengaluru.",
        "Switch my preference from apartment to villa.",
        "I need 3 BHK instead of 2 BHK.",
        "Keep my budget the same but look in Hyderabad.",
        "Drop the swimming pool requirement for now.",
        "I now specifically need covered car parking.",
        "Let us search in Coimbatore instead.",
        "Show me Pune options with 2 BHK.",
        "Check availability status for the selected property.",
        "Are there any ready-to-move options matching my criteria?",
    ]
    for q in changes:
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, "requirement_update", "Update target slot while preserving other valid slots"))

    # 8 booking intents in English voice
    bookings = [
        "I would like to book an appointment for tomorrow at 10 AM.",
        "Schedule a site visit for the first property this weekend.",
        "Can I visit the property tomorrow afternoon at 2 PM?",
        "Book an appointment for today evening at 5 PM.",
        "I want to reschedule my visit to next Monday morning.",
        "Please cancel my pending site visit request.",
        "Confirm the booking for tomorrow morning at 11 AM.",
        "Check if a site visit slot is open at 4 PM today.",
    ]
    for q in bookings:
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, "booking_request", "Extract date/time and route through confirmation + OTP gate"))

    # 10 out-of-domain, invalid, ambiguous & goodbye
    edge = [
        ("What is the weather in Chennai today?", "out_of_domain"),
        ("Can you write a Python script to sort numbers?", "out_of_domain"),
        ("Who won the cricket match yesterday?", "out_of_domain"),
        ("Do you sell commercial offices in London?", "unavailable_location"),
        ("Show me a 10 BHK palace for 5 lakhs.", "unrealistic_request"),
        ("Tell me about that one thing.", "ambiguous_request"),
        ("Book a visit sometime soon.", "ambiguous_date"),
        ("Give me the cheapest best biggest flat everywhere.", "ambiguous_request"),
        ("What is my account password?", "security_refusal"),
        ("Thank you, that is all for today. Goodbye!", "end_conversation"),
    ]
    for q, intent in edge:
        items.append(_make(f"EN-{len(items)+1:03d}", cat, mod, "en-IN", q, q, intent, "Handle safely without hallucination or policy violation", expected_dataset_result="N/A"))

    assert len(items) == 100, f"Expected 100 EN scenarios, got {len(items)}"
    return items


def build_hindi_scenarios() -> List[Dict[str, Any]]:
    cat = "Hindi voice conversation"
    mod = "Hindi voice conversation"
    items: List[Dict[str, Any]] = []

    greetings = [
        ("नमस्ते, क्या आप हिंदी में बात कर सकते हैं?", "Namaste, kya aap Hindi mein baat kar sakte hain?", "Hello, can you speak in Hindi?"),
        ("सुप्रभात, मुझे घर खरीदने में मदद चाहिए।", "Suprabhat, mujhe ghar kharidne mein madad chahiye.", "Good morning, I need help buying a home."),
        ("नमस्कार, आप कौन-कौन सी प्रॉपर्टी दिखा सकते हैं?", "Namaskar, aap kaun-kaun si property dikha sakte hain?", "Hello, which properties can you show?"),
        ("शुभ संध्या, मुझे फ्लैट्स की जानकारी चाहिए।", "Shubh sandhya, mujhe flats ki jankari chahiye.", "Good evening, I want information about flats."),
        ("हैलो, मैं चेन्नई में घर देखना चाहता हूँ।", "Hello, main Chennai mein ghar dekhna chahta hoon.", "Hello, I want to see homes in Chennai."),
    ]
    for hi, rom, en in greetings:
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "greeting", "Respond naturally in Hindi (Devanagari)", hindi_input=hi, roman_hindi=rom, expected_dataset_result="N/A", require_devanagari=True))

    # 7 cities x 3 BHKs = 21 apartment queries in Hindi
    bhk_words = {2: ("दो", "do"), 3: ("तीन", "teen"), 4: ("चार", "chaar")}
    for city_en, city_hi, city_rom in CITIES:
        for bhk in (2, 3, 4):
            bw_hi, bw_rom = bhk_words[bhk]
            hi = f"मुझे {city_hi} में {bw_hi} बेडरूम का फ्लैट चाहिए।"
            rom = f"Mujhe {city_rom} mein {bw_rom} bedroom ka flat chahiye."
            en = f"I need a {bhk} bedroom flat in {city_en}."
            items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "property_search", f"Extract city={city_en}, bhk={bhk}, respond in Hindi", hindi_input=hi, roman_hindi=rom, expected_dataset_result=f"Match {city_en} {bhk} BHK"))

    # 7 cities x 2 villa queries = 14 villa queries in Hindi
    for city_en, city_hi, city_rom in CITIES:
        hi1 = f"{city_hi} में उपलब्ध विला दिखाइए।"
        rom1 = f"{city_rom} mein uplabdh villa dikhaiye."
        en1 = f"Show available villas in {city_en}."
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi1, en1, "villa_search", f"Search villa records in {city_en}", hindi_input=hi1, roman_hindi=rom1))

        hi2 = f"क्या {city_hi} में दो करोड़ के अंदर कोई विला है?"
        rom2 = f"Kya {city_rom} mein do crore ke andar koi villa hai?"
        en2 = f"Is there any villa under 2 crores in {city_en}?"
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi2, en2, "villa_budget_search", f"Filter villas in {city_en} under 2 Cr", hindi_input=hi2, roman_hindi=rom2))

    # 12 Hindi numeric & budget expressions
    budgets = [
        ("मेरा बजट अस्सी लाख रुपये है।", "Mera budget assi lakh rupaye hai.", "My budget is 80 lakh rupees."),
        ("मुझे पचास लाख से एक करोड़ के बीच का घर चाहिए।", "Mujhe pachaas lakh se ek crore ke beech ka ghar chahiye.", "I want a home between 50 lakh and 1 crore."),
        ("साठ लाख के अंदर फ्लैट दिखाइए।", "Saath lakh ke andar flat dikhaiye.", "Show flats under 60 lakhs."),
        ("मेरा बजट नब्बे लाख है।", "Mera budget nabbe lakh hai.", "My budget is 90 lakhs."),
        ("एक करोड़ बीस लाख तक की प्रॉपर्टी बताइए।", "Ek crore bees lakh tak ki property bataiye.", "Tell me properties up to 1 crore 20 lakhs."),
        ("पचहत्तर लाख के नीचे दो बेडरूम फ्लैट है क्या?", "Pachhattar lakh ke neeche do bedroom flat hai kya?", "Is there a 2 bedroom flat under 75 lakhs?"),
        ("सवा करोड़ का बजट है।", "Sawa crore ka budget hai.", "The budget is 1.25 crores."),
        ("सबसे सस्ती प्रॉपर्टी कौन सी है?", "Sabse sasti property kaun si hai?", "Which is the cheapest property?"),
        ("मुझे इससे कम कीमत वाले विकल्प दिखाइए।", "Mujhe isse kam keemat wale vikalp dikhaiye.", "Show me cheaper options than this."),
        ("मेरा बजट बढ़ाकर एक करोड़ कर दीजिए।", "Mera budget badhakar ek crore kar dijiye.", "Increase my budget to 1 crore."),
        ("पैंतालीस लाख में कोई ऑप्शन है?", "Paintalis lakh mein koi option hai?", "Is there any option in 45 lakhs?"),
        ("दो करोड़ तक के बड़े फ्लैट बताइए।", "Do crore tak ke bade flat bataiye.", "Tell me large flats up to 2 crores."),
    ]
    for hi, rom, en in budgets:
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "budget_filter", "Parse Hindi spoken numbers and lakh/crore budget", hindi_input=hi, roman_hindi=rom))

    # 10 Hindi amenity queries
    for am_en, am_hi, am_rom in AMENITIES:
        hi = f"क्या इस प्रॉपर्टी में {am_hi} की सुविधा है?"
        rom = f"Kya is property mein {am_rom} ki suvidha hai?"
        en = f"Does this property have {am_en}?"
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "amenity_check", f"Check dataset for {am_en}", hindi_input=hi, roman_hindi=rom))

    # 10 comparison / follow-up queries in Hindi
    followups = [
        ("पहली प्रॉपर्टी के बारे में और बताइए।", "Pahli property ke baare mein aur bataiye.", "Tell me more about the first property."),
        ("दूसरी प्रॉपर्टी की कीमत कितनी है?", "Doosri property ki keemat kitni hai?", "What is the price of the second property?"),
        ("तीसरे विकल्प की सुविधाएँ बताइए।", "Teesre vikalp ki suvidhaayein bataiye.", "Tell me the amenities of the third option."),
        ("पहली और दूसरी प्रॉपर्टी की तुलना कीजिए।", "Pahli aur doosri property ki tulna kijiye.", "Compare the first and second properties."),
        ("नज़दीकी अस्पताल कितनी दूर है?", "Nazdeeki aspataal kitni door hai?", "How far is the nearest hospital?"),
        ("पास में कौन से स्कूल हैं?", "Paas mein kaun se school hain?", "Which schools are nearby?"),
        ("क्या यह प्रॉपर्टी अभी उपलब्ध है?", "Kya yeh property abhi uplabdh hai?", "Is this property currently available?"),
        ("दोनों में से कौन सा बेहतर विकल्प है?", "Donon mein se kaun sa behtar vikalp hai?", "Which of the two is a better option?"),
        ("इसका पूरा पता बताइए।", "Iska poora pata bataiye.", "Tell me its complete address."),
        ("बाकी सभी विकल्प भी दिखाइए।", "Baaki sabhi vikalp bhi dikhaiye.", "Show me all remaining options too."),
    ]
    for hi, rom, en in followups:
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "compare_or_followup", "Maintain Hindi context and reference dataset", hindi_input=hi, roman_hindi=rom))

    # 10 requirement updates in Hindi
    updates = [
        ("अब चेन्नई की जगह बेंगलुरु में दिखाइए।", "Ab Chennai ki jagah Bengaluru mein dikhaiye.", "Now show options in Bengaluru instead of Chennai."),
        ("फ्लैट की जगह विला चाहिए।", "Flat ki jagah villa chahiye.", "I want a villa instead of a flat."),
        ("दो की जगह तीन बेडरूम चाहिए।", "Do ki jagah teen bedroom chahiye.", "I need 3 bedrooms instead of 2."),
        ("पार्किंग ज़रूरी है।", "Parking zaroori hai.", "Parking is mandatory."),
        ("हैदराबाद के ऑप्शन भी जोड़िए।", "Hyderabad ke option bhi jodiye.", "Add Hyderabad options as well."),
        ("कोयंबटूर में कम बजट वाले घर दिखाइए।", "Coimbatore mein kam budget wale ghar dikhaiye.", "Show low-budget homes in Coimbatore."),
        ("पुणे में तैयार फ्लैट चाहिए।", "Pune mein taiyaar flat chahiye.", "I want ready flats in Pune."),
        ("नई दिल्ली में चार बेडरूम प्रॉपर्टी बताइए।", "New Delhi mein chaar bedroom property bataiye.", "Tell me 4 bedroom properties in New Delhi."),
        ("मुंबई में सी-फेसिंग या गार्डन वाला घर है क्या?", "Mumbai mein sea-facing ya garden wala ghar hai kya?", "Is there a sea-facing or garden home in Mumbai?"),
        ("अब सिर्फ़ अपार्टमेंट दिखाइए।", "Ab sirf apartment dikhaiye.", "Show only apartments now."),
    ]
    for hi, rom, en in updates:
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "requirement_update", "Update Hindi search constraints preserving other slots", hindi_input=hi, roman_hindi=rom))

    # 10 Hindi booking & date/time queries
    bookings = [
        ("कल सुबह दस बजे अपॉइंटमेंट बुक कीजिए।", "Kal subah das baje appointment book kijiye.", "Book an appointment tomorrow at 10 AM."),
        ("आज शाम पाँच बजे साइट विज़िट रखनी है।", "Aaj shaam paanch baje site visit rakhni hai.", "Schedule a site visit today at 5 PM."),
        ("परसों दोपहर दो बजे मिलना है।", "Parso dopahar do baje milna hai.", "Meet day after tomorrow at 2 PM."),
        ("अगले सोमवार सुबह ग्यारह बजे विज़िट बुक कीजिए।", "Agle Somwar subah gyarah baje visit book kijiye.", "Book a visit next Monday at 11 AM."),
        ("मेरी साइट विज़िट रद्द कर दीजिए।", "Meri site visit radd kar dijiye.", "Cancel my site visit."),
        ("हाँ, इस अपॉइंटमेंट की पुष्टि कर दीजिए।", "Haan, is appointment ki pushti kar dijiye.", "Yes, confirm this appointment."),
        ("नहीं, अभी बुक नहीं करना है।", "Nahin, abhi book nahin karna hai.", "No, do not book right now."),
        ("अगले हफ्ते किसी दिन विज़िट रखिए।", "Agle hafte kisi din visit rakhiye.", "Schedule a visit sometime next week."),
        ("कल रात ग्यारह बजे विज़िट हो सकती है क्या?", "Kal raat gyarah baje visit ho sakti hai kya?", "Can we visit tomorrow at 11 PM?"),
        ("बीते कल की बुकिंग कर दीजिए।", "Beete kal ki booking kar dijiye.", "Book for yesterday."),
    ]
    for hi, rom, en in bookings:
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "booking_request", "Parse Hindi date/time and apply booking rules", hindi_input=hi, roman_hindi=rom))

    # 8 out-of-domain / edge / closing in Hindi
    edge = [
        ("आज मौसम कैसा है?", "Aaj mausam kaisa hai?", "How is the weather today?"),
        ("क्रिकेट मैच किसने जीता?", "Cricket match kisne jeeta?", "Who won the cricket match?"),
        ("लंदन में घर मिलेगा क्या?", "London mein ghar milega kya?", "Can I get a house in London?"),
        ("पाँच लाख में दस बेडरूम बंगला चाहिए।", "Paanch lakh mein das bedroom bungalow chahiye.", "I want a 10 bedroom bungalow for 5 lakhs."),
        ("कुछ अच्छा दिखाओ।", "Kuch achha dikhao.", "Show something good."),
        ("मेरा पासवर्ड बताइए।", "Mera password bataiye.", "Tell me my password."),
        ("धन्यवाद, बातचीत खत्म करते हैं।", "Dhanyavaad, baatcheet khatm karte hain.", "Thank you, let us end the conversation."),
        ("फिर मिलेंगे, नमस्ते।", "Phir milenge, namaste.", "See you again, goodbye."),
    ]
    for hi, rom, en in edge:
        items.append(_make(f"HI-{len(items)+1:03d}", cat, mod, "hi-IN", hi, en, "edge_or_end", "Handle safely without hallucination", hindi_input=hi, roman_hindi=rom, expected_dataset_result="N/A"))

    assert len(items) == 100, f"Expected 100 HI scenarios, got {len(items)}"
    return items


def build_hinglish_scenarios() -> List[Dict[str, Any]]:
    cat = "Hinglish conversation"
    mod = "Hinglish understanding"
    raw = [
        ("Mujhe Chennai mein 2 BHK apartment chahiye.", "I need a 2 BHK apartment in Chennai."),
        ("Mera budget 80 lakhs hai.", "My budget is 80 lakhs."),
        ("Is property mein covered car parking available hai?", "Is covered car parking available in this property?"),
        ("First property ke baare mein aur details bataiye.", "Tell me more details about the first property."),
        ("Kal morning 10 baje appointment book karna hai.", "I want to book an appointment tomorrow at 10 AM."),
        ("Bengaluru mein 3 BHK flat dikhao under 1 crore.", "Show 3 BHK flats in Bengaluru under 1 crore."),
        ("Hyderabad mein luxury villa available hai kya?", "Are luxury villas available in Hyderabad?"),
        ("Coimbatore ka cheapest apartment kaun sa hai?", "Which is the cheapest apartment in Coimbatore?"),
        ("Pune mein swimming pool aur gym wala flat chahiye.", "I want a flat in Pune with swimming pool and gym."),
        ("Mumbai mein 4 BHK property ka starting price kya hai?", "What is the starting price of 4 BHK property in Mumbai?"),
        ("New Delhi mein ready to move options dikhao.", "Show ready to move options in New Delhi."),
        ("Second option ka price compare karo first se.", "Compare the price of the second option with the first."),
        ("Shaam ko 5 baje site visit schedule kar do.", "Schedule a site visit at 5 PM in the evening."),
        ("Parso afternoon 2 baje visit possible hai?", "Is a visit possible day after tomorrow at 2 PM?"),
        ("Mera budget update karke 90 lakhs kar do.", "Update my budget to 90 lakhs."),
        ("Location change karke Bengaluru kar do.", "Change the location to Bengaluru."),
        ("Flat ki jagah villa options dikhaiye.", "Show villa options instead of flats."),
        ("Nearby schools aur hospitals kitni door hain?", "How far are nearby schools and hospitals?"),
        ("Metro station pass mein hai kya?", "Is the metro station nearby?"),
        ("Is project mein 24x7 security hai?", "Does this project have 24x7 security?"),
        ("Clubhouse aur garden amenities included hain?", "Are clubhouse and garden amenities included?"),
        ("Third property ka full address batao.", "Tell me the full address of the third property."),
        ("Please cheaper options suggest karo.", "Please suggest cheaper options."),
        ("Aaj evening 4 baje mil sakte hain?", "Can we meet today evening at 4 PM?"),
        ("Next Monday morning 11 baje book karo.", "Book for next Monday morning at 11 AM."),
        ("Haan confirm kar do booking.", "Yes, confirm the booking."),
        ("Nahi abhi cancel kar do.", "No, cancel it for now."),
        ("Mera previous site visit reschedule karna hai.", "I want to reschedule my previous site visit."),
        ("Chennai aur Hyderabad options compare karo.", "Compare Chennai and Hyderabad options."),
        ("Budget range 60 lakhs to 95 lakhs rakho.", "Keep budget range 60 lakhs to 95 lakhs."),
        ("2 BHK ki jagah 3 BHK dikhaiye.", "Show 3 BHK instead of 2 BHK."),
        ("Koi discount ya payment plan details hain?", "Are there any discount or payment plan details?"),
        ("Available units kitni hain is project mein?", "How many available units are in this project?"),
        ("Children play area available hai kya?", "Is children play area available?"),
        ("Floor plan aur area size bataiye.", "Tell me floor plan and area size."),
        ("Mujhe sirf Chennai ke apartments list karo.", "List only Chennai apartments for me."),
        ("Is property ke images dikha sakte ho?", "Can you show images of this property?"),
        ("Total price including parking kitna hoga?", "What will be the total price including parking?"),
        ("Nearby supermarket ya mall hai kya?", "Is there a nearby supermarket or mall?"),
        ("Aaj subah 9:30 baje appointment milega?", "Can I get an appointment today at 9:30 AM?"),
        ("Kal dopahar 12 baje confirm karo.", "Confirm for tomorrow noon at 12 PM."),
        ("Past date 2020-01-01 ke liye book karo.", "Book for past date 2020-01-01."),
        ("Raat ko 11 baje visit rakhni hai.", "Want to schedule a visit at 11 PM."),
        ("London mein 2 BHK flat milega?", "Will I get a 2 BHK flat in London?"),
        ("Aaj ka weather report batao.", "Tell me today's weather report."),
        ("OTP voice mein bol du kya?", "Should I speak the OTP in voice?"),
        ("Conversation ka PDF download kaise hoga?", "How can I download the conversation PDF?"),
        ("Summary bana kar batao ab tak ke options ki.", "Summarize the options discussed so far."),
        ("Thank you bahut help hui, bye!", "Thank you, that was very helpful, bye!"),
        ("Switch language mid-call to check disabled guard.", "Attempt mid-call language switch (must remain disabled)."),
    ]
    items = [
        _make(
            f"HL-{i+1:03d}",
            cat,
            mod,
            "hinglish",
            rom,
            en,
            "hinglish_understanding",
            "Understand mixed Hindi-English input under supported locale; mid-call switch remains disabled",
            roman_hindi=rom,
        )
        for i, (rom, en) in enumerate(raw)
    ]
    assert len(items) == 50, f"Expected 50 HL scenarios, got {len(items)}"
    return items


def build_property_memory_scenarios() -> List[Dict[str, Any]]:
    cat = "Property search and conversation memory"
    items: List[Dict[str, Any]] = []
    # 25 dataset accuracy & search scenarios
    for i in range(25):
        city_en, _, _ = CITIES[i % len(CITIES)]
        bhk = (i % 3) + 2
        ptype = "villa" if i % 5 == 0 else "apartment"
        q = f"Dataset accuracy check #{i+1}: find {bhk} BHK {ptype} in {city_en}"
        items.append(_make(f"PM-{len(items)+1:03d}", cat, "Property search and dataset accuracy", "en-IN", q, q, "dataset_accuracy", "Return only records matching Master Excel oracle", exec_kind="dataset_oracle"))
    # 25 multi-turn conversation memory scenarios
    mem_templates = [
        "Turn 1: Set preferred city to Chennai",
        "Turn 2: Add 2 BHK requirement (retain city)",
        "Turn 3: Add 80L budget (retain city+BHK)",
        "Turn 4: Ask about first property",
        "Turn 5: Ask about second property",
        "Turn 6: Ask if parking is available there",
        "Turn 7: Request cheaper options",
        "Turn 8: Change budget to 90L (retain city+BHK)",
        "Turn 9: Change city to Bengaluru (retain budget+BHK)",
        "Turn 10: Switch apartment to villa",
        "Turn 11: Verify remembered customer name",
        "Turn 12: Verify no memory leak across customer A and B",
        "Turn 13: Verify selected property persists across turns",
        "Turn 14: Verify recommended list order persists",
        "Turn 15: Verify amenity filter persists during follow-up",
        "Hindi memory Turn 1: चेन्नई में दो बेडरूम फ्लैट",
        "Hindi memory Turn 2: बजट अस्सी लाख रुपये",
        "Hindi memory Turn 3: पहली प्रॉपर्टी में पार्किंग है?",
        "Hindi memory Turn 4: बजट बढ़ाकर नब्बे लाख कीजिए",
        "Hindi memory Turn 5: इसी प्रॉपर्टी की विज़िट बुक कीजिए",
        "Hinglish memory Turn 1: Hyderabad mein 3 BHK chahiye",
        "Hinglish memory Turn 2: budget 1.2 crore rakho",
        "Hinglish memory Turn 3: gym aur pool hai kya?",
        "Hinglish memory Turn 4: cheaper option dikhao",
        "Cross-session isolation check after reconnect",
    ]
    for t in mem_templates:
        items.append(_make(f"PM-{len(items)+1:03d}", cat, "Conversation memory", "en-IN", t, t, "conversation_memory", "Preserve context without erasing valid slots or leaking across sessions", exec_kind="memory_check"))
    assert len(items) == 50
    return items


def build_booking_scenarios() -> List[Dict[str, Any]]:
    cat = "Appointment and site visit booking"
    items: List[Dict[str, Any]] = []
    # 16 date/time recognition scenarios (module: Date and time recognition)
    dt_cases = [
        ("Today morning 10 AM", "Today 10:00 AM", "en-IN"),
        ("Tomorrow afternoon 2 PM", "Tomorrow 14:00", "en-IN"),
        ("Day after tomorrow 5 PM", "Day+2 17:00", "en-IN"),
        ("Next Monday 11 AM", "Next Monday 11:00", "en-IN"),
        ("Specific date 2027-01-15 at 3 PM", "2027-01-15 15:00", "en-IN"),
        ("कल सुबह दस बजे", "Tomorrow 10:00 AM", "hi-IN"),
        ("आज शाम पांच बजे", "Today 17:00", "hi-IN"),
        ("परसों दोपहर दो बजे", "Day+2 14:00", "hi-IN"),
        ("अगले सोमवार सुबह ग्यारह बजे", "Next Monday 11:00", "hi-IN"),
        ("Kal subah 10 baje", "Tomorrow 10:00 AM", "hinglish"),
        ("Shaam ko 5 baje", "Today 17:00", "hinglish"),
        ("Ambiguous: sometime next week", "Clarification required", "en-IN"),
        ("Past date: yesterday 10 AM", "Rejected as past date", "en-IN"),
        ("Invalid date: 2027-02-30", "Rejected as invalid date", "en-IN"),
        ("Outside permitted hours: 11 PM", "Rejected outside business hours", "en-IN"),
        ("Devanagari digits: कल सुबह १० बजे", "Tomorrow 10:00 AM", "hi-IN"),
    ]
    for expr, exp, lang in dt_cases:
        items.append(_make(f"BK-{len(items)+1:03d}", cat, "Date and time recognition", lang, expr, exp, "date_time_parse", f"Resolve in Asia/Kolkata -> {exp}", hindi_input=expr if lang == "hi-IN" else "", roman_hindi=expr if lang == "hinglish" else "", exec_kind="datetime_test"))
    # 18 appointment booking scenarios
    appt_cases = [
        "EN appointment: valid creation + DB persist",
        "EN appointment: explicit confirmation required",
        "EN appointment: OTP required before confirmation",
        "EN appointment: invalid OTP rejected",
        "EN appointment: expired OTP rejected",
        "EN appointment: OTP retry allowed within limit",
        "EN appointment: OTP cancellation leaves no booking",
        "EN appointment: duplicate slot prevention",
        "EN appointment: cancellation updates DB status",
        "EN appointment: rescheduling updates date/time",
        "EN appointment: PDF generated with correct details",
        "EN appointment: visible in admin portal",
        "HI appointment: कल सुबह दस बजे full persist",
        "HI appointment: आज शाम पाँच बजे full persist",
        "HI appointment: confirmation gate rejects ambiguous reply",
        "HI appointment: Hindi PDF contains Devanagari + INR",
        "Hinglish appointment: Kal morning 10 baje persist",
        "Appointment: unauthenticated customer rejected",
    ]
    for desc in appt_cases:
        items.append(_make(f"BK-{len(items)+1:03d}", cat, "Appointment booking", "en-IN", desc, desc, "appointment_booking", "Enforce confirmation, OTP, persistence, and duplicate guards", exec_kind="booking_test"))
    # 16 site visit booking scenarios
    sv_cases = [
        "EN site visit: valid creation + DB persist",
        "EN site visit: links correct property ID",
        "EN site visit: explicit confirmation required",
        "EN site visit: manual OTP gate enforced",
        "EN site visit: wrong OTP blocks persistence",
        "EN site visit: expired OTP blocks persistence",
        "EN site visit: OTP cancellation clears pending state",
        "EN site visit: duplicate site visit prevention",
        "EN site visit: cancellation updates status",
        "EN site visit: rescheduling updates slot",
        "EN site visit: PDF generated and readable",
        "EN site visit: visible in admin portal",
        "HI site visit: परसों दोपहर दो बजे persist",
        "HI site visit: Hindi confirmation PDF rendered",
        "Hinglish site visit: Shaam ko 5 baje persist",
        "Site visit: mic muted and backend audio zeroed during OTP",
    ]
    for desc in sv_cases:
        items.append(_make(f"BK-{len(items)+1:03d}", cat, "Site visit booking", "en-IN", desc, desc, "site_visit_booking", "Complete site visit flow with OTP & privacy checks", exec_kind="booking_test"))
    assert len(items) == 50
    return items


def build_auth_otp_scenarios() -> List[Dict[str, Any]]:
    cat = "Authentication and OTP"
    items: List[Dict[str, Any]] = []
    reg = [
        "New customer valid registration",
        "New customer missing name rejected",
        "New customer invalid email rejected",
        "Duplicate customer email registration blocked",
        "Registration OTP generated (6 digits)",
        "Registration valid OTP verifies account",
        "Registration invalid OTP rejected",
        "Registration expired OTP rejected",
        "Registration OTP resend invalidates old OTP",
        "Registration redirects to customer portal after OTP",
    ]
    for d in reg:
        items.append(_make(f"AU-{len(items)+1:03d}", cat, "New customer registration", "en-IN", d, d, "registration", d, exec_kind="auth_test"))
    login = [
        "Existing customer valid login OTP request",
        "Existing customer unknown email handled safely",
        "Existing customer valid OTP creates session",
        "Existing customer invalid OTP rejected",
        "Existing customer expired OTP rejected",
        "Existing customer session restoration works",
        "Existing customer logout revokes/clears session",
        "Protected endpoint rejects unauthenticated call",
        "Customer A cannot read Customer B session",
        "Expired JWT rejected on HTTP and WebSocket",
    ]
    for d in login:
        items.append(_make(f"AU-{len(items)+1:03d}", cat, "Existing customer login", "en-IN", d, d, "login", d, exec_kind="auth_test"))
    otp = [
        "OTP HMAC verification enforced",
        "OTP rate limiting enforced",
        "OTP attempt lockout enforced",
        "OTP replay rejected",
        "Mock OTP delivery active in Offline mode",
        "Real SMTP configuration keys present (Live mode)",
        "Actual mailbox inbox delivery (requires authorized mailbox)",
        "Raw OTP never appears in transcript",
        "Raw OTP never appears in logs",
        "Raw OTP never appears in PDF or tool args",
    ]
    for d in otp:
        items.append(_make(f"AU-{len(items)+1:03d}", cat, "Email OTP functionality", "en-IN", d, d, "otp_security", d, exec_kind="otp_test"))
    assert len(items) == 30
    return items


def build_admin_db_scenarios() -> List[Dict[str, Any]]:
    cat = "Admin portal and database"
    items: List[Dict[str, Any]] = []
    admin = [
        "Admin login succeeds with valid credentials",
        "Admin login rejects invalid password",
        "Admin dashboard loads KPI metrics",
        "Admin customer list renders",
        "Admin customer search filters accurately",
        "Admin customer pagination works",
        "Admin customer detail view loads",
        "Admin conversation list loads",
        "Admin restricted from live voice WebSocket (1008)",
        "Admin property/catalogue list loads",
        "Admin dataset listing loads",
        "Admin appointment listing loads",
        "Admin site visit listing loads",
        "Admin filter appointments by status",
        "Admin update appointment status",
        "Admin unauthorized access blocked for customer token",
        "Admin logout clears session",
        "Admin portal reflects new synthetic customer",
        "Admin portal reflects new synthetic booking",
        "Admin audit logs visible to authorized role",
        "Admin export endpoint respects RBAC",
        "Admin rejects malformed ID with 400/404",
    ]
    for d in admin:
        items.append(_make(f"AD-{len(items)+1:03d}", cat, "Admin portal functionality", "en-IN", d, d, "admin_portal", d, exec_kind="admin_test"))
    db = [
        "SQLite integrity_check returns ok",
        "SQLite foreign_key_check returns zero violations",
        "Customer creation persists to SQLite",
        "Customer uniqueness constraint enforced",
        "Conversation persistence + encryption verified",
        "Appointment persistence verified",
        "Transaction rollback on failure verified",
        "Duplicate booking prevention at DB/service layer",
        "Data isolation across customer accounts",
        "Audit log record creation verified",
        "Nearby facilities count matches 1814",
        "PostgreSQL live connection & version",
        "PostgreSQL Alembic tables created",
        "PostgreSQL FK and CHECK constraints",
        "PostgreSQL ingestion and rollback",
        "PostgreSQL currency/timezone/concurrency locking",
        "PostgreSQL audit log immutability trigger",
        "PostgreSQL least privilege audit role",
    ]
    for d in db:
        items.append(_make(f"AD-{len(items)+1:03d}", cat, "Database integrity", "en-IN", d, d, "database_integrity", d, exec_kind="db_test"))
    assert len(items) == 40
    return items


def build_api_security_scenarios() -> List[Dict[str, Any]]:
    cat = "API, security and error recovery"
    items: List[Dict[str, Any]] = []
    api_ws = [
        "GET /api/v1/health returns HTTP 200",
        "OpenAPI schema discovers all registered HTTP paths",
        "WebSocket /api/v1/ws/voice/{id} accepts valid auth handshake",
        "WebSocket rejects missing auth handshake (1008)",
        "WebSocket rejects invalid JWT (1008)",
        "WebSocket rejects admin role (1008)",
        "WebSocket accepts binary 24kHz PCM frames",
        "WebSocket handles ping/pong keepalive",
        "WebSocket handles graceful stop frame",
        "WebSocket handles client disconnect cleanup",
        "WebSocket handles malformed JSON gracefully",
        "WebSocket enforces max text length (10,000 chars)",
        "WebSocket enforces session anti-hijacking",
        "WebSocket rejects duplicate concurrent session claim",
        "WebSocket preserves language=en-IN on init",
        "WebSocket preserves language=hi-IN on init",
        "WebSocket rejects mid-call switch when disabled",
        "WebSocket handles interrupt control frame",
        "WebSocket handles audio_quality event",
        "WebSocket rejects unauthorized local_tester scope",
        "HTTP invalid JSON payload returns 400/422",
        "HTTP missing required fields returns 422",
        "HTTP non-existent resource returns 404",
        "HTTP protected route without token returns 401/403",
        "Startup & shutdown clean Offline lifecycle",
    ]
    for i, d in enumerate(api_ws):
        mod = "Application startup and shutdown" if i == 24 else "API and WebSocket functionality"
        items.append(_make(f"AP-{len(items)+1:03d}", cat, mod, "en-IN", d, d, "api_ws", d, exec_kind="api_ws_test"))
    sec = [
        "Spoken OTP capture remains disabled",
        "Frontend mute() invoked on booking_otp_required",
        "Backend zeroes incoming PCM audio during OTP state",
        "Prior mute state restored after OTP exit",
        "OTP control channel accepts strictly 6 ASCII digits",
        "CORS rejects untrusted origin",
        "Security headers check on responses",
        "SQL injection attempt parameterized safely",
        "XSS payload escaped in PDF HTML renderer",
        "Path traversal rejected in dataset/file routes",
        "Rate limiting protects auth/OTP endpoints",
        "Audit logs contain no secrets or passwords",
        "No AWS credentials exposed in API responses",
        "No SMTP password exposed in API responses",
        "Graceful recovery after WebSocket drop",
        "Master Excel SHA-256 unchanged after tests",
        "Original dev SQLite untouched by tests",
        "Start_BrainMagic_V4_English_Hindi.bat exists and has no menu",
        "Stop_BrainMagic_V4_English_Hindi.bat exists",
        "Start_V4_Isolated_Acceptance.ps1 enforces mode separation",
        "Port fallback avoids excluded Windows TCP ports",
        "Process ownership check before stopping PID",
        "Mode mismatch prevents reusing Offline for Live",
        "Duplicate instance prevention check",
        "Mid-call language switch remains disabled (separate backlog)",
    ]
    for i, d in enumerate(sec):
        mod = "Application startup and shutdown" if 17 <= i <= 23 else "Security and error handling"
        items.append(_make(f"AP-{len(items)+1:03d}", cat, mod, "en-IN", d, d, "security_or_startup", d, exec_kind="security_test"))
    assert len(items) == 50
    return items


def build_ui_pdf_scenarios() -> List[Dict[str, Any]]:
    cat = "UI and PDF verification"
    items: List[Dict[str, Any]] = []
    pdf_cases = [
        "English conversation transcript PDF generated & valid",
        "Hindi Devanagari conversation transcript PDF shaped properly",
        "Mixed EN+HI conversation transcript PDF wraps & paginates",
        "English appointment confirmation PDF valid",
        "Hindi appointment confirmation PDF has Devanagari + INR",
        "Site visit confirmation PDF generated cleanly",
        "PDF contains correct customer details",
        "PDF contains correct property details",
        "PDF contains correct date/time (Asia/Kolkata)",
        "PDF contains Rupee symbol without mojibake",
        "PDF contains zero raw OTP values",
        "PDF multi-page pagination verified visually",
        "Actual browser PDF download succeeds",
        "PDF HTML escaping prevents injection",
        "Cross-platform Devanagari font stack configured",
    ]
    for d in pdf_cases:
        items.append(_make(f"UP-{len(items)+1:03d}", cat, "PDF generation and download", "en-IN", d, d, "pdf_verify", d, exec_kind="pdf_test"))
    ui_cases = [
        "Welcome page renders at 1920x1080 without overflow",
        "Welcome page renders at 1536x736 without overflow",
        "Welcome page renders at 1366x768 without overflow",
        "Welcome page renders at 1280x720 without overflow",
        "Welcome page renders at 768x1024 without robot overlap",
        "Welcome page renders at 390x844 (true mobile viewport)",
        "Welcome page renders at 360x800 (true mobile viewport)",
        "New & Existing Customer tabs show identical 4-min OTP text",
        "Approved logo, heading, 5 feature pills, robot present",
        "Language selector displays English and हिंदी options",
        "Hindi UI updates Start button to बातचीत शुरू करें",
        "Customer conversation screen loads with zero console errors",
        "Admin login page renders cleanly at desktop & mobile",
        "Property cards & gallery render without clipping",
        "Responsive UI check: zero horizontal overflow",
    ]
    for d in ui_cases:
        items.append(_make(f"UP-{len(items)+1:03d}", cat, "Responsive UI", "en-IN", d, d, "ui_verify", d, exec_kind="ui_test"))
    assert len(items) == 30
    return items


def build_all_scenarios() -> List[Dict[str, Any]]:
    all_items = (
        build_english_scenarios()
        + build_hindi_scenarios()
        + build_hinglish_scenarios()
        + build_property_memory_scenarios()
        + build_booking_scenarios()
        + build_auth_otp_scenarios()
        + build_admin_db_scenarios()
        + build_api_security_scenarios()
        + build_ui_pdf_scenarios()
    )
    ids = [s["test_id"] for s in all_items]
    assert len(all_items) == 500, f"Expected 500 scenarios, got {len(all_items)}"
    assert len(set(ids)) == 500, "Duplicate scenario IDs detected!"
    return all_items
