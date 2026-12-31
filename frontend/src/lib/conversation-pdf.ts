import { jsPDF } from "jspdf";
import type { LiveTranscriptMessage } from "@/lib/live-transcript";

type ConversationPdfInput = {
  entries: LiveTranscriptMessage[];
  sessionId?: string | null;
  startedAt?: Date | null;
  profile?: Record<string, any>;
  fallbackName?: string;
  fallbackPhone?: string;
  fallbackEmail?: string;
};

export function containsDevanagari(text: string): boolean {
  return /[\u0900-\u097F]/.test(String(text ?? ""));
}

const escapeHtml = (raw: string): string =>
  String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

export function sanitizeConversationText(raw: string, preserveDevanagari = true): string {
  const cleaned = String(raw ?? "")
    .replace(/Bearer\s+[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+/gi, "[REDACTED]")
    .replace(/\beyJ[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\b/g, "[REDACTED]")
    .replace(/\[(Tool Call Result|BookingDiag|TranscriptDiag|NovaEventDiag|PerfDiag)[^\]]*\]/gi, "")
    .replace(/\b(otp|one[\s-]?time[\s-]?password|verification\s*code|security\s*code|pin)\b([^0-9\n]{0,30})\b(\d{4,8})\b/gi, "$1$2[REDACTED]")
    .replace(/(ओटीपी|सत्यापन\s*कोड|वेरिफिकेशन\s*कोड)([^0-9\u0966-\u096F\n]{0,30})([0-9\u0966-\u096F]{4,8})/g, "$1$2[REDACTED]")
    .replace(/[\u2022\u2023\u25E6\u2043\u2219]/g, "-")
    .replace(/[\u2013\u2014]/g, "-")
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"');
  if (preserveDevanagari) {
    return cleaned.replace(/[^\x20-\x7E\r\n\u0900-\u097F\u20B9]/g, "").trim();
  }
  return cleaned.replace(/\u20B9/g, "INR ").replace(/[^\x20-\x7E\r\n]/g, "").trim();
}

export function buildConversationPdfHtml(input: ConversationPdfInput): string {
  const safeEntries = Array.isArray(input.entries) ? input.entries : [];
  const messages = safeEntries.filter((entry) => String(entry?.text ?? "").trim().length > 0);
  if (!messages.length) throw new Error("A conversation transcript is required.");
  const safeProfile = input.profile && typeof input.profile === "object" ? input.profile : {};
  const rawDate = input.startedAt instanceof Date && !Number.isNaN(input.startedAt.getTime()) ? input.startedAt : new Date();
  let formattedDate = "";
  try {
    formattedDate = rawDate.toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
  } catch {
    formattedDate = rawDate.toISOString();
  }
  const rows = messages.map((entry) => {
    const ts = String(entry?.timestamp || "").trim();
    const speaker = String(entry?.speaker || (entry?.role === "user" ? "Customer" : "Robot")).trim();
    const body = sanitizeConversationText(String(entry?.text ?? ""), true);
    if (!body) return "";
    const heading = ts ? `${ts} - ${speaker}` : speaker;
    return `<div class="msg"><div class="speaker">${escapeHtml(heading)}</div><div class="body">${escapeHtml(body)}</div></div>`;
  }).join("");
  return `<!doctype html><html lang="hi"><head><meta charset="utf-8"><title>Real Estate Voice Conversation</title>
<style>
  @page { size: A4; margin: 15mm; }
  body { font-family: "Nirmala UI", "Noto Sans Devanagari", "Kohinoor Devanagari", "Mangal", sans-serif; color: #0f172a; line-height: 1.55; font-size: 10.5pt; }
  h1 { font-size: 16pt; color: #0f3654; margin: 0 0 8pt; }
  .meta { font-size: 9.5pt; color: #334155; margin-bottom: 12pt; }
  .msg { margin-bottom: 10pt; page-break-inside: avoid; }
  .speaker { font-weight: 700; color: #0f3654; font-size: 10pt; }
  .body { white-space: pre-wrap; word-wrap: break-word; }
</style></head><body>
<h1>Real Estate Voice Conversation</h1>
<div class="meta">
  <div>Conversation reference: ${escapeHtml(String(input.sessionId || "Unavailable"))}</div>
  <div>Conversation date and time: ${escapeHtml(formattedDate)}</div>
  <div>Customer: ${escapeHtml(String(safeProfile.full_name || safeProfile.fullName || input.fallbackName || "Unavailable"))}</div>
  <div>Mobile: ${escapeHtml(String(safeProfile.phone || safeProfile.mobile_number || input.fallbackPhone || "Not available in this session"))}</div>
  <div>Email: ${escapeHtml(String(safeProfile.email || input.fallbackEmail || "Not available in this session"))}</div>
</div>
<h2>Complete conversation transcript</h2>
${rows}
</body></html>`;
}

export function buildConversationPdf({
  entries,
  sessionId,
  startedAt,
  profile = {},
  fallbackName,
  fallbackPhone,
  fallbackEmail,
}: ConversationPdfInput): jsPDF {
  const safeEntries = Array.isArray(entries) ? entries : [];
  const messages = safeEntries.filter((entry) => String(entry?.text ?? "").trim().length > 0);
  if (!messages.length) throw new Error("A conversation transcript is required.");

  const safeProfile = profile && typeof profile === "object" ? profile : {};
  const rawDate = startedAt instanceof Date && !Number.isNaN(startedAt.getTime()) ? startedAt : new Date();
  let formattedDate = "";
  try {
    formattedDate = rawDate.toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
  } catch {
    formattedDate = rawDate.toISOString();
  }

  const doc = new jsPDF({ unit: "mm", format: "a4" });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 15;
  let y = 18;

  const sanitizePdfText = (raw: string): string =>
    String(raw ?? "")
      .replace(/Bearer\s+[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+/gi, "[REDACTED]")
      .replace(/\beyJ[A-Za-z0-9\-_]{10,}\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\b/g, "[REDACTED]")
      .replace(/\[(Tool Call Result|BookingDiag|TranscriptDiag|NovaEventDiag|PerfDiag)[^\]]*\]/gi, "")
      .replace(/\u20B9/g, "INR ")
      .replace(/[\u2022\u2023\u25E6\u2043\u2219]/g, "-")
      .replace(/[\u2013\u2014]/g, "-")
      .replace(/[\u2018\u2019]/g, "'")
      .replace(/[\u201C\u201D]/g, '"')
      .replace(/[^\x20-\x7E\r\n]/g, "")
      .trim();

  const write = (value: unknown, style: "normal" | "bold" = "normal") => {
    const text = sanitizePdfText(String(value ?? "").trim());
    if (!text) return;
    doc.setFont("helvetica", style);
    doc.setFontSize(style === "bold" ? 11 : 10);
    const lines = doc.splitTextToSize(text, pageWidth - margin * 2);
    for (const line of lines) {
      if (y + 5 > pageHeight - 18) {
        doc.addPage();
        y = 18;
      }
      doc.text(line, margin, y);
      y += 5;
    }
    y += 2;
  };

  doc.setFont("helvetica", "bold");
  doc.setFontSize(17);
  doc.text("Real Estate Voice Conversation", margin, y);
  y += 10;
  write(`Conversation reference: ${sessionId || "Unavailable"}`);
  write(`Conversation date and time: ${formattedDate}`);
  write(`Customer: ${safeProfile.full_name || safeProfile.fullName || fallbackName || "Unavailable"}`);
  write(`Mobile: ${safeProfile.phone || safeProfile.mobile_number || fallbackPhone || "Not available in this session"}`);
  write(`Email: ${safeProfile.email || fallbackEmail || "Not available in this session"}`);
  y += 3;
  write("Complete conversation transcript", "bold");

  const propertySummary = (property: any) => {
    if (!property || typeof property !== "object") return "Property";
    const name = property?.project_name || property?.Project_Name || property?.property_name || "Property";
    const projectId = property?.project_id || property?.Project_ID;
    const location = [property?.locality || property?.Locality, property?.city || property?.City].filter(Boolean).join(", ");
    const configuration = property?.configuration || property?.BHK_Options || property?.configuration_type;
    const price = property?.indicative_demo_price_label || property?.indicative_price_display || property?.indicative_demo_price_range;
    const facts = [projectId, location, configuration, price].filter(Boolean).join(" | ");
    return `${name}${facts ? ` (${facts})` : ""}`;
  };

  for (const entry of messages) {
    const cleanBody = sanitizePdfText(String(entry?.text ?? ""));
    if (!cleanBody) continue;
    // Keep timestamp header together with at least the first line of the message body
    if (y + 11 > pageHeight - margin) {
      doc.addPage();
      y = 16;
    }
    const ts = String(entry?.timestamp || "").trim();
    const speaker = String(entry?.speaker || (entry?.role === "user" ? "Customer" : "Robot")).trim();
    write(ts ? `${ts} - ${speaker}` : speaker, "bold");
    write(cleanBody);
    for (const part of Array.isArray(entry.richParts) ? entry.richParts : []) {
      if (!part || typeof part !== "object") continue;
      if (part.kind === "catalogue") {
        write("Property recommendations discussed:", "bold");
        const seenIds = new Set<string>();
        for (const property of Array.isArray(part.properties) ? part.properties : []) {
          const pid = String(property?.project_id || property?.Project_ID || "").trim();
          if (pid && seenIds.has(pid)) continue;
          if (pid) seenIds.add(pid);
          write(`- ${propertySummary(property)}`);
        }
      } else if (part.kind === "property") {
        write("Property details discussed:", "bold");
        write(propertySummary(part.property));
        const gallery = part.gallery;
        if (Array.isArray(gallery?.images) && gallery.images.length) {
          write(`Images discussed: ${gallery.images.map((image: any) => image?.label || image?.category).filter(Boolean).join(", ")}`);
        } else if (gallery?.unavailable_reason || gallery?.message) {
          write(`Image availability: ${gallery.unavailable_reason || gallery.message}`);
        }
      } else if (part.kind === "visitor_pass") {
        const booking = part.booking && typeof part.booking === "object" ? part.booking : {};
        write("Confirmed appointment / Digital Visitor Pass:", "bold");
        write(`Status: ${booking.booking_status || booking.status || "Confirmed"}`);
        write(`Visiting ID: ${booking.visiting_id || "Unavailable"}`);
        write(`Property: ${booking.property_name || booking.project_name || "Unavailable"}`);
        write(`Address: ${booking.property_address || "Unavailable"}`);
        write(`Appointment: ${booking.visit_date || "Unavailable"} at ${booking.visit_time || "Unavailable"}`);
        write(`Advisor: ${booking.assigned_agent || booking.assigned_agent_name || "Unavailable"}`);
      }
    }
    y += 2;
  }

  const totalPages = doc.getNumberOfPages();
  for (let page = 1; page <= totalPages; page += 1) {
    doc.setPage(page);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8);
    doc.text(`Page ${page} of ${totalPages}`, pageWidth - margin, pageHeight - 8, { align: "right" });
  }
  return doc;
}
