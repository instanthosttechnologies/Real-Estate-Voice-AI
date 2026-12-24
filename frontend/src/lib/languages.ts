export type SupportedAppLocale = "en-IN" | "hi-IN";

export interface AppLanguageConfig {
  locale: SupportedAppLocale;
  displayName: string;
  nativeLabel: string;
  speechLang: string;
  wsLanguage: string;
  defaultVoiceId: string;
  startButtonLabel: string;
  spotlightIntro: string;
  assistantGreeting: string;
}

export const DEFAULT_APP_LANGUAGE: SupportedAppLocale = "en-IN";

export const APP_LANGUAGE_REGISTRY: Record<SupportedAppLocale, AppLanguageConfig> = {
  "en-IN": {
    locale: "en-IN",
    displayName: "English",
    nativeLabel: "English",
    speechLang: "en-US",
    wsLanguage: "en-US",
    defaultVoiceId: "matthew",
    startButtonLabel: "Start Conversation",
    spotlightIntro:
      "Welcome to Brainmagic! I'm your property assistant. Let's explore properties that match your preferences. When you find one you like, I can help you schedule a site visit. Select Start Conversation to begin.",
    assistantGreeting: "How can I help you today?",
  },
  "hi-IN": {
    locale: "hi-IN",
    displayName: "Hindi",
    nativeLabel: "हिंदी",
    speechLang: "hi-IN",
    wsLanguage: "hi-IN",
    defaultVoiceId: "kiara",
    startButtonLabel: "बातचीत शुरू करें",
    spotlightIntro:
      "ब्रेनमैजिक में आपका स्वागत है! मैं आपका प्रॉपर्टी असिस्टेंट हूँ। आइए, आपकी पसंद और ज़रूरतों के अनुसार प्रॉपर्टी खोजते हैं। जब आपको कोई प्रॉपर्टी पसंद आए, तो मैं आपकी साइट विज़िट बुक करने में मदद कर सकता हूँ। शुरू करने के लिए बातचीत शुरू करें बटन चुनें।",
    assistantGreeting: "बताइए, आज मैं आपकी कैसे मदद कर सकता हूँ?",
  },
};

export const SUPPORTED_APP_LANGUAGES: AppLanguageConfig[] = Object.values(APP_LANGUAGE_REGISTRY);

export function resolveAppLanguage(input?: string | null): AppLanguageConfig {
  const raw = String(input || "").trim().toLowerCase();
  if (raw === "hi" || raw === "hi-in" || raw === "hindi" || raw === "hinglish") {
    return APP_LANGUAGE_REGISTRY["hi-IN"];
  }
  return APP_LANGUAGE_REGISTRY["en-IN"];
}
