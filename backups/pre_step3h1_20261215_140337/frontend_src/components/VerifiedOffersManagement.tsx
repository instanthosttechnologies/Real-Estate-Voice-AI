"use client";

import React, { useEffect, useState, useCallback } from "react";
import {
  Tag,
  Plus,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Building2,
  Calendar,
  ShieldCheck,
  FileText,
  BadgePercent,
  X,
} from "lucide-react";
import { api } from "@/lib/api";

export interface PropertyOfferItem {
  id: string;
  project_id: string;
  property_name: string;
  offer_title: string;
  discount_type: string;
  discount_value: number | null;
  price_applicability: string;
  complimentary_benefit: string | null;
  valid_from: string;
  valid_until: string;
  eligibility_conditions: string;
  official_source: string;
  last_verified_at: string | null;
  verified_by_user: string | null;
  is_active: boolean;
}

export function VerifiedOffersManagement() {
  const [offers, setOffers] = useState<PropertyOfferItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Form state
  const [projectId, setProjectId] = useState("");
  const [propertyName, setPropertyName] = useState("");
  const [offerTitle, setOfferTitle] = useState("");
  const [discountType, setDiscountType] = useState<"percentage" | "fixed_amount">("percentage");
  const [discountValue, setDiscountValue] = useState<string>("");
  const [priceApplicability, setPriceApplicability] = useState("Base Selling Price (BSP)");
  const [complimentaryBenefit, setComplimentaryBenefit] = useState("");
  const [validFrom, setValidFrom] = useState(new Date().toISOString().split("T")[0]);
  const [validUntil, setValidUntil] = useState("2026-12-31");
  const [eligibilityConditions, setEligibilityConditions] = useState("Valid on bookings with official developer advance.");
  const [officialSource, setOfficialSource] = useState("Official Developer Launch Bulletin");

  const fetchOffers = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await api.admin.getOffers();
      setOffers(data || []);
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to load verified promotional offers.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchOffers();
  }, [fetchOffers]);

  const handleCreateOffer = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId || !propertyName || !offerTitle || !validFrom || !validUntil) {
      setErrorMsg("Please fill in all required fields (Project ID, Property Name, Title, and Dates).");
      return;
    }

    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      await api.admin.createOffer({
        project_id: projectId.trim(),
        property_name: propertyName.trim(),
        offer_title: offerTitle.trim(),
        discount_type: discountType,
        discount_value: discountValue ? parseFloat(discountValue) : null,
        price_applicability: priceApplicability.trim(),
        complimentary_benefit: complimentaryBenefit.trim() || null,
        valid_from: validFrom,
        valid_until: validUntil,
        eligibility_conditions: eligibilityConditions.trim(),
        official_source: officialSource.trim(),
        is_active: true,
      });

      setSuccessMsg(`Verified offer for ${propertyName} created successfully.`);
      setModalOpen(false);
      // Reset form
      setProjectId("");
      setPropertyName("");
      setOfferTitle("");
      setDiscountValue("");
      setComplimentaryBenefit("");
      fetchOffers();
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to create verified promotional offer.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="bg-white border border-sky-100 rounded-2xl shadow-sm overflow-hidden mb-8">
      {/* Header */}
      <div className="p-4 sm:p-6 border-b border-sky-100 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center space-x-2 text-amber-600 mb-1">
            <Tag className="w-4 h-4" />
            <span className="text-xs font-bold uppercase tracking-wider">Promotional Engine</span>
          </div>
          <h2 className="text-lg font-bold text-slate-900">Verified Developer Offers & Discounts</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Strictly administrator-managed promotional benefits. The AI Robot quotes offers ONLY from this verified table.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={fetchOffers}
            disabled={loading}
            className="p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-50 transition-colors"
            title="Refresh Offers"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-sky-600" : ""}`} />
          </button>

          <button
            type="button"
            onClick={() => {
              setModalOpen(true);
              setErrorMsg(null);
              setSuccessMsg(null);
            }}
            className="inline-flex items-center space-x-1.5 px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold shadow-xs transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>Add Verified Offer</span>
          </button>
        </div>
      </div>

      {/* Notifications */}
      {successMsg && (
        <div className="p-4 bg-emerald-50 border-b border-emerald-100 flex items-center space-x-2 text-emerald-800 text-xs">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 flex-shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}
      {errorMsg && (
        <div className="p-4 bg-rose-50 border-b border-rose-100 flex items-center space-x-2 text-rose-800 text-xs">
          <AlertCircle className="w-4 h-4 text-rose-600 flex-shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Offers Table */}
      <div className="overflow-x-auto">
        {loading ? (
          <div className="py-12 text-center">
            <RefreshCw className="w-6 h-6 text-sky-600 animate-spin mx-auto mb-2" />
            <p className="text-xs text-slate-500">Loading verified promotional offers...</p>
          </div>
        ) : offers.length === 0 ? (
          <div className="py-12 text-center bg-slate-50/50">
            <Tag className="w-10 h-10 text-slate-300 mx-auto mb-2" />
            <p className="text-sm font-semibold text-slate-700">No Verified Promotional Offers</p>
            <p className="text-xs text-slate-400 mt-1 max-w-md mx-auto">
              Our anti-hallucination policy ensures the AI never invents discounts. Add an official developer circular offer to make it available to the robot.
            </p>
          </div>
        ) : (
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="bg-slate-50/70 border-b border-slate-200 text-slate-500 font-bold uppercase tracking-wider text-[11px]">
                <th className="py-3 px-4">Project & Property</th>
                <th className="py-3 px-4">Offer Title</th>
                <th className="py-3 px-4">Discount / Benefit</th>
                <th className="py-3 px-4">Validity Period</th>
                <th className="py-3 px-4">Official Verification</th>
                <th className="py-3 px-4 text-center">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {offers.map((offer) => (
                <tr key={offer.id} className="hover:bg-slate-50/60 transition-colors">
                  <td className="py-3.5 px-4 font-medium">
                    <div className="flex items-center space-x-2">
                      <div className="p-1.5 rounded-md bg-sky-50 text-sky-700 font-mono text-[10px] font-bold border border-sky-100">
                        {offer.project_id}
                      </div>
                      <span className="font-bold text-slate-900">{offer.property_name}</span>
                    </div>
                  </td>
                  <td className="py-3.5 px-4">
                    <span className="font-semibold text-slate-900">{offer.offer_title}</span>
                    <p className="text-[11px] text-slate-500 mt-0.5 line-clamp-1">{offer.eligibility_conditions}</p>
                  </td>
                  <td className="py-3.5 px-4">
                    {offer.discount_value !== null ? (
                      <span className="inline-flex items-center gap-1 font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                        <BadgePercent className="w-3 h-3" />
                        {offer.discount_type === "percentage"
                          ? `${offer.discount_value}% Off`
                          : `₹${offer.discount_value.toLocaleString()} Off`}
                      </span>
                    ) : (
                      <span className="text-slate-400 italic">No cash discount</span>
                    )}
                    {offer.complimentary_benefit && (
                      <p className="text-[11px] text-amber-800 font-medium mt-1">
                        + {offer.complimentary_benefit}
                      </p>
                    )}
                  </td>
                  <td className="py-3.5 px-4">
                    <div className="flex items-center space-x-1 text-slate-600">
                      <Calendar className="w-3.5 h-3.5 text-slate-400" />
                      <span>{offer.valid_from} to {offer.valid_until}</span>
                    </div>
                  </td>
                  <td className="py-3.5 px-4">
                    <div className="flex items-center space-x-1.5 text-slate-700">
                      <ShieldCheck className="w-3.5 h-3.5 text-sky-600 flex-shrink-0" />
                      <span className="truncate max-w-[200px]" title={offer.official_source}>
                        {offer.official_source}
                      </span>
                    </div>
                    {offer.verified_by_user && (
                      <span className="text-[10px] text-slate-400">By {offer.verified_by_user}</span>
                    )}
                  </td>
                  <td className="py-3.5 px-4 text-center">
                    {offer.is_active ? (
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                        Active
                      </span>
                    ) : (
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-slate-100 text-slate-600 border border-slate-200">
                        Inactive
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Add Offer Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-xs animate-in fade-in">
          <div className="bg-white rounded-2xl max-w-lg w-full shadow-2xl border border-sky-100 overflow-hidden">
            <div className="p-5 border-b border-sky-100 flex items-center justify-between bg-slate-50">
              <div className="flex items-center space-x-2 text-sky-900 font-bold">
                <Tag className="w-5 h-5 text-sky-600" />
                <span>Add Verified Promotional Offer</span>
              </div>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="text-slate-400 hover:text-slate-700 p-1 rounded-lg"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateOffer} className="p-6 space-y-4 max-h-[80vh] overflow-y-auto">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                    Project ID *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. PRJ_029"
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs font-mono focus:ring-2 focus:ring-sky-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                    Property Name *
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. Godrej Aristocrat"
                    value={propertyName}
                    onChange={(e) => setPropertyName(e.target.value)}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  Offer Title *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Festive Launch Privilege"
                  value={offerTitle}
                  onChange={(e) => setOfferTitle(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                    Discount Type
                  </label>
                  <select
                    value={discountType}
                    onChange={(e) => setDiscountType(e.target.value as any)}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none bg-white"
                  >
                    <option value="percentage">Percentage (%)</option>
                    <option value="fixed_amount">Fixed Amount (₹)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                    Discount Value
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    placeholder={discountType === "percentage" ? "e.g. 2.0" : "e.g. 100000"}
                    value={discountValue}
                    onChange={(e) => setDiscountValue(e.target.value)}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  Complimentary Benefit
                </label>
                <input
                  type="text"
                  placeholder="e.g. Complimentary Covered Car Parking & Club Membership"
                  value={complimentaryBenefit}
                  onChange={(e) => setComplimentaryBenefit(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                    Valid From *
                  </label>
                  <input
                    type="date"
                    required
                    value={validFrom}
                    onChange={(e) => setValidFrom(e.target.value)}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                    Valid Until *
                  </label>
                  <input
                    type="date"
                    required
                    value={validUntil}
                    onChange={(e) => setValidUntil(e.target.value)}
                    className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  Official Verification Source *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Developer Circular GC-2026/09"
                  value={officialSource}
                  onChange={(e) => setOfficialSource(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 uppercase tracking-wider mb-1">
                  Eligibility Terms
                </label>
                <textarea
                  rows={2}
                  value={eligibilityConditions}
                  onChange={(e) => setEligibilityConditions(e.target.value)}
                  className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs focus:ring-2 focus:ring-sky-500 focus:outline-none"
                />
              </div>

              <div className="pt-2 flex justify-end space-x-2">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="px-4 py-2 border border-slate-300 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 bg-sky-600 hover:bg-sky-700 text-white rounded-lg text-xs font-bold shadow-xs transition-colors disabled:opacity-50"
                >
                  {submitting ? "Saving..." : "Verify & Save Offer"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
