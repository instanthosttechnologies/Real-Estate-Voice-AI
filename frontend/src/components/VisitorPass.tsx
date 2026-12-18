"use client";

import React, { useState } from "react";

export interface VisitorPassData {
  id?: string;
  visiting_id?: string;
  property_name?: string;
  project_name?: string;
  property_address?: string;
  city?: string;
  customer_name?: string;
  contact_number?: string;
  customer_email?: string;
  email?: string;
  visit_date?: string;
  visit_time?: string;
  assigned_agent?: string;
  appointment_type?: string;
  booking_status?: string;
  status?: string;
}

function displayValue(value?: string): string {
  return value?.trim() || "Not recorded";
}

export function VisitorPass({
  booking,
}: {
  booking: VisitorPassData;
}) {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");

  const visitingId = booking.visiting_id || "";
  const status = booking.booking_status || booking.status || "Not recorded";
  const propertyName = booking.property_name || booking.project_name;

  const fields: [string, string][] = [
    ["Property", displayValue(propertyName)],
    ["Property address", displayValue(booking.property_address)],
    ["City", displayValue(booking.city)],
    ["Visitor name", displayValue(booking.customer_name)],
    ["Phone number", displayValue(booking.contact_number)],
    ["Email", displayValue(booking.customer_email || booking.email)],
    ["Visit date", displayValue(booking.visit_date)],
    ["Time slot", displayValue(booking.visit_time)],
    ["Assigned advisor", displayValue(booking.assigned_agent)],
    ["Appointment type", displayValue(booking.appointment_type)],
    ["Booking status", status],
  ];

  const canDownload =
    Boolean(visitingId) &&
    ["confirmed", "rescheduled"].includes(status.toLowerCase());

  const downloadPdf = async () => {
    if (!canDownload) return;

    setDownloading(true);
    setError("");

    try {
      const { jsPDF } = await import("jspdf");

      const doc = new jsPDF({
        orientation: "portrait",
        unit: "mm",
        format: "a4",
      });

      doc.setProperties({
        title: `Visitor Pass - ${visitingId}`,
        subject: "Property Site Visit Appointment",
        author: "BrainMagic Real Estate AI",
      });

      doc.setFillColor(15, 53, 85);
      doc.rect(0, 0, 210, 48, "F");

      doc.setTextColor(255, 255, 255);
      doc.setFontSize(12);
      doc.text("BRAINMAGIC REAL ESTATE AI", 15, 13);

      doc.setFontSize(24);
      doc.text("DIGITAL VISITOR PASS", 15, 26);

      doc.setFontSize(11);
      doc.text(
        `Appointment status: ${status.toUpperCase()}`,
        15,
        38
      );

      doc.setTextColor(30, 41, 59);
      doc.setFontSize(10);
      doc.text("VISITING ID", 15, 60);

      doc.setFontSize(19);
      doc.setFont("helvetica", "bold");
      doc.text(visitingId, 15, 70);

      doc.setDrawColor(203, 213, 225);
      doc.line(15, 77, 195, 77);

      let y = 87;

      for (const [label, value] of fields) {
        doc.setFontSize(9);
        doc.setFont("helvetica", "normal");

        const lines = doc.splitTextToSize(value, 175);
        const height = 10 + lines.length * 5;

        if (y + height > 270) {
          doc.addPage();
          y = 20;
        }

        doc.setTextColor(100, 116, 139);
        doc.text(label.toUpperCase(), 15, y);

        doc.setTextColor(15, 23, 42);
        doc.setFontSize(11);
        doc.text(lines, 15, y + 6);

        y += height;
      }

      if (y > 265) {
        doc.addPage();
        y = 20;
      }

      doc.setFontSize(9);
      doc.setTextColor(100, 116, 139);
      doc.text(
        "Development demo appointment - not a real-world admission pass.",
        15,
        y + 4
      );

      const safeId = visitingId.replace(/[^a-zA-Z0-9_-]/g, "_");
      doc.save(`Visitor_Pass_${safeId}.pdf`);
    } catch {
      setError("Unable to generate the PDF. Please try again.");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <article className="my-3 w-full overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-900 shadow-lg">
      <div className="bg-gradient-to-r from-slate-950 to-sky-900 p-5 text-white">
        <p className="text-xs font-semibold tracking-widest text-sky-200">
          BRAINMAGIC REAL ESTATE AI
        </p>

        <h3 className="mt-2 text-xl font-bold">
          Site Visit Confirmed — Digital Visitor Pass
        </h3>

        <p className="mt-2 text-sm font-medium text-sky-100">
          Appointment status: {status}
        </p>
      </div>

      <div className="space-y-4 p-5">
        <div className="rounded-xl border border-blue-200 bg-blue-50 p-4">
          <p className="text-xs font-bold text-blue-700">
            VISITING ID
          </p>

          <p className="mt-1 break-all text-xl font-bold text-slate-900">
            {visitingId || "Not recorded"}
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {fields.map(([label, value]) => (
            <div
              key={label}
              className="rounded-xl border border-slate-100 bg-slate-50 p-3"
            >
              <p className="text-xs font-medium text-slate-500">
                {label}
              </p>

              <p className="mt-1 break-words text-sm font-semibold text-slate-900">
                {value}
              </p>
            </div>
          ))}
        </div>

        <p className="text-xs text-slate-500">
          Development demo appointment. Not a real-world admission pass.
        </p>

        <button
          type="button"
          disabled={downloading || !canDownload}
          onClick={() => void downloadPdf()}
          className="w-full rounded-xl bg-blue-600 px-4 py-3 text-sm font-bold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {downloading
            ? "Generating PDF..."
            : "Download Site Visit PDF"}
        </button>

        {error && (
          <p role="alert" className="text-sm text-red-600">
            {error}
          </p>
        )}
      </div>
    </article>
  );
}
