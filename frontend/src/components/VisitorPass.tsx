"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";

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
      const safeId = visitingId.replace(/[^a-zA-Z0-9_-]/g, "_");
      const blob = booking.id
        ? await api.customer.downloadAppointmentPdfBlob(booking.id)
        : await api.customer.downloadSiteVisitPdfBlob(booking);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `Visitor_Pass_${safeId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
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
