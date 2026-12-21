export type TranscriptRole = "user" | "assistant";

export type TranscriptRichPart =
  | { kind: "catalogue"; properties: any[]; showAll: boolean }
  | { kind: "property"; property: any; gallery?: any; returnProperties?: any[]; showAll?: boolean }
  | { kind: "visitor_pass"; booking: any };

export interface LiveTranscriptMessage {
  id: string;
  turnId?: string;
  role: TranscriptRole;
  speaker: "Customer" | "Robot";
  text: string;
  isFinal: boolean;
  timestamp: string;
  richParts?: TranscriptRichPart[];
}

export function attachRichPartToAssistantTurn(
  messages: LiveTranscriptMessage[],
  part: TranscriptRichPart,
  targetId?: string,
): LiveTranscriptMessage[] {
  const index = targetId
    ? messages.findIndex((message) => message.id === targetId && message.role === "assistant")
    : [...messages].map((message) => message.role).lastIndexOf("assistant");
  if (index < 0) return messages;
  const updated = [...messages];
  const current = updated[index];
  const parts = current.richParts || [];
  // Tool and streaming callbacks can echo the same payload; keep one part per kind/project set.
  const key = (candidate: TranscriptRichPart) => candidate.kind === "catalogue"
    ? `catalogue:${candidate.properties.map((property) => property.project_id).join(",")}`
    : candidate.kind === "visitor_pass"
      ? `visitor_pass:${candidate.booking.visiting_id}`
      : `property:${candidate.property?.project_id || candidate.gallery?.project_id || "unknown"}`;
  const duplicateIndex = parts.findIndex((candidate) => key(candidate) === key(part));
  if (duplicateIndex >= 0) {
    const previousPart = parts[duplicateIndex];
    if (previousPart.kind === "property" && part.kind === "property" && part.gallery) {
      const mergedParts = [...parts];
      mergedParts[duplicateIndex] = { ...previousPart, ...part, property: { ...previousPart.property, ...part.property } };
      updated[index] = { ...current, richParts: mergedParts };
      return updated;
    }
    return messages;
  }
  updated[index] = { ...current, richParts: [...parts, part] };
  return updated;
}

const PROPER_NOUN_MAP: Record<string, string> = {
  bangalore: "Bangalore",
  bengaluru: "Bengaluru",
  chennai: "Chennai",
  hyderabad: "Hyderabad",
  mumbai: "Mumbai",
  pune: "Pune",
  delhi: "Delhi",
  whitefield: "Whitefield",
  sarjapur: "Sarjapur",
  indiranagar: "Indiranagar",
  koramangala: "Koramangala",
  marathahalli: "Marathahalli",
  bellandur: "Bellandur",
  hebbal: "Hebbal",
  yelahanka: "Yelahanka",
  omr: "OMR",
  ecr: "ECR",
  velachery: "Velachery",
  gachibowli: "Gachibowli",
  bhk: "BHK",
  "1bhk": "1BHK",
  "2bhk": "2BHK",
  "3bhk": "3BHK",
  "4bhk": "4BHK",
  "5bhk": "5BHK",
  villa: "Villa",
  villas: "Villas",
  penthouse: "Penthouse",
  penthouses: "Penthouses",
  duplex: "Duplex",
  "brain magic": "Brain Magic",
  ai: "AI",
};

const normalizeSpacing = (text: string) =>
  text
    .replace(/[\r\n\t]+/g, " ")
    .replace(/\s{2,}/g, " ")
    .replace(/\s+([,.;!?।])/g, "$1")
    .replace(/([,;:])(?=\S)/g, "$1 ")
    .trim();

const normalizeFinalForComparison = (text: string) =>
  normalizeSpacing(text).toLocaleLowerCase().replace(/[.!?।]+$/, "");

const normalizeToken = (token: string) =>
  token.replace(/^[^a-z0-9\u0900-\u097f]+|[^a-z0-9\u0900-\u097f]+$/gi, "").toLowerCase();

function mergeTranscriptFragment(previous: string, rawDelta: string): string {
  const delta = normalizeSpacing(rawDelta);
  const current = normalizeSpacing(previous);
  if (!current) return delta;
  if (!delta || current === delta || current.endsWith(delta)) return current;
  if (delta.startsWith(current)) return delta;
  if (current.startsWith(delta)) return current;

  const currentNorm = normalizeFinalForComparison(current);
  const deltaNorm = normalizeFinalForComparison(delta);
  if (deltaNorm.length >= 16 && currentNorm.includes(deltaNorm)) {
    return current;
  }

  const oldTokens = current.split(" ");
  const newTokens = delta.split(" ");
  const maxOverlap = Math.min(oldTokens.length, newTokens.length, 12);
  let overlap = 0;
  for (let size = maxOverlap; size > 0; size -= 1) {
    const oldTail = oldTokens.slice(-size).map(normalizeToken);
    const newHead = newTokens.slice(0, size).map(normalizeToken);
    if (oldTail.every((token, index) => token && token === newHead[index])) {
      overlap = size;
      break;
    }
  }

  const remainder = newTokens.slice(overlap).join(" ");
  if (!remainder) return current;
  const separator = /^[,.;!?;:]/.test(remainder) ? "" : " ";
  return normalizeSpacing(`${current}${separator}${remainder}`);
}

export function updateLiveTranscript(
  messages: LiveTranscriptMessage[],
  role: TranscriptRole,
  delta: string,
  isFinal: boolean,
  now: Date = new Date(),
  turnId?: string,
): LiveTranscriptMessage[] {
  const rawTrimmed = (delta || "").trim();
  if (rawTrimmed.startsWith("{") && rawTrimmed.endsWith("}") && /"interrupted"\s*:/.test(rawTrimmed)) {
    return messages;
  }
  const text = normalizeSpacing(delta || "");
  const lastIndex = messages.length - 1;
  const last = messages[lastIndex];

  if (!text) {
    if (!isFinal || !last || last.role !== role || last.isFinal) return messages;
    const updated = [...messages];
    updated[lastIndex] = { ...last, isFinal: true };
    return updated;
  }

  if (last && last.role === role && turnId && last.turnId === turnId) {
    // A complete cumulative final transcript must not
    // be appended to the same already-streamed response.
    const currentText = normalizeSpacing(last.text);
    const incomingText = normalizeSpacing(delta);

    const mergedText =
      isFinal &&
      incomingText &&
      incomingText.toLowerCase().startsWith(
        currentText.toLowerCase()
      )
        ? incomingText
        : mergeTranscriptFragment(last.text, delta);

    const nextFinal = isFinal || last.isFinal;
    if (mergedText === last.text && nextFinal === last.isFinal) return messages;
    const updated = [...messages];
    updated[lastIndex] = { ...last, text: mergedText, isFinal: nextFinal };
    return updated;
  }

  if (
    last &&
    last.role === role &&
    last.isFinal &&
    normalizeFinalForComparison(last.text) === normalizeFinalForComparison(text)
  ) {
    if (last.text === text) return messages;
    const updated = [...messages];
    updated[lastIndex] = { ...last, text };
    return updated;
  }

  if (last && last.role === role && !last.isFinal) {
    const mergedText = mergeTranscriptFragment(last.text, delta);
    if (mergedText === last.text && (!isFinal || last.isFinal)) return messages;
    const updated = [...messages];
    updated[lastIndex] = {
      ...last,
      text: mergedText,
      isFinal: isFinal || last.isFinal,
    };
    return updated;
  }

  const updated = [...messages];
  if (last && !last.isFinal) updated[lastIndex] = { ...last, isFinal: true };
  updated.push({
    id: `msg_${now.getTime()}_${Math.random().toString(36).slice(2, 7)}`,
    turnId,
    role,
    speaker: role === "user" ? "Customer" : "Robot",
    text,
    isFinal,
    timestamp: now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
  });
  return updated;
}

function beginsAsQuestion(text: string): boolean {
  const englishQuestion = /^(?:what|where|when|why|who|whom|whose|which|how|any)\b|^(?:can|could|would|will|do|does|did|is|are|have|has)\s+(?:you|we|i|it|there|this|that|the)\b/i;
  const hindiQuestion = /^(?:क्या|कौन|कहाँ|कहां|कब|क्यों|कैसे|कितना|कितनी|कितने|किस)/;
  const hinglishQuestion = /^(?:kya|kaun|kahan|kab|kyun|kaise|kitna|kitni|kitne|kis)\b/i;
  const clauses = [text, text.split(/[,;]\s*/).pop() || text];
  return clauses.some((clause) =>
    englishQuestion.test(clause) || hindiQuestion.test(clause) || hinglishQuestion.test(clause),
  );
}

export function formatTranscriptText(text: string, isFinal: boolean): string {
  let formatted = normalizeSpacing(text);
  if (!formatted) return "";

  formatted = formatted.charAt(0).toLocaleUpperCase() + formatted.slice(1);
  formatted = formatted.replace(/([.!?]\s+)([a-z])/g, (_, punctuation: string, letter: string) =>
    `${punctuation}${letter.toUpperCase()}`,
  );
  formatted = formatted
    .replace(/\bi\b/g, "I")
    .replace(/\bi'm\b/gi, "I'm")
    .replace(/\bi've\b/gi, "I've")
    .replace(/\bi'll\b/gi, "I'll")
    .replace(/\bi'd\b/gi, "I'd")
    .replace(/\bim\b/gi, "I'm")
    .replace(/\bive\b/gi, "I've")
    .replace(/\bill\b/gi, "I'll");

  for (const [lower, proper] of Object.entries(PROPER_NOUN_MAP)) {
    formatted = formatted.replace(new RegExp(`\\b${lower}\\b`, "gi"), proper);
  }

  if (isFinal && !/[.!?।]$/.test(formatted)) {
    formatted += beginsAsQuestion(formatted) ? "?" : ".";
  }
  return formatted;
}
