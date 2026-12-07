"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  X,
  Maximize2,
  ExternalLink,
  ShieldAlert,
  Building2,
  Sparkles,
  MapPin,
} from "lucide-react";
import {
  isApprovedIllustrativePropertyImage,
  isVerifiedOfficialPropertyPhoto,
} from "@/lib/property-catalogue";

export interface PropertyImageItem {
  project_id?: string;
  label: string;
  category?: string;
  url: string;
  description?: string;
  disclaimer?: string;
  image_mode?: string;
  is_illustrative?: boolean;
  image_verification_status?: string;
}

export interface PropertyGalleryData {
  project_id?: string;
  project_name: string;
  developer_name?: string;
  city?: string;
  locality?: string;
  images: PropertyImageItem[];
  disclaimer?: string;
  image_mode?: string;
  image_verification_status?: string;
  image_source?: string;
  official_url?: string;
  message?: string;
  has_images?: boolean;
  unavailable_reason?: string;
}

interface PropertyImageGalleryProps {
  gallery: PropertyGalleryData | null;
  onClose: () => void;
}

export function PropertyImageGallery({ gallery, onClose }: PropertyImageGalleryProps) {
  const [selectedImage, setSelectedImage] = useState<PropertyImageItem | null>(null);
  const [failedUrls, setFailedUrls] = useState<Record<string, boolean>>({});
  const [loadedUrls, setLoadedUrls] = useState<Record<string, boolean>>({});
  const loadedUrlsRef = useRef<Set<string>>(new Set());
  const failedUrlsRef = useRef<Set<string>>(new Set());
  const galleryImages = useMemo(() => {
    const projectId = gallery?.project_id;
    return (gallery?.images || []).filter((image) =>
      Boolean(projectId) && image.project_id === projectId &&
      (
        (isVerifiedOfficialPropertyPhoto(image) &&
          /^https?:\/\//i.test(image.url || "")) ||
        isApprovedIllustrativePropertyImage(image)
      ),
    );
  }, [gallery?.images, gallery?.project_id]);

  useEffect(() => {
    setSelectedImage(null);
  }, [gallery?.project_id, gallery?.images]);

  useEffect(() => {
    const timers = galleryImages
      .filter((image) => !loadedUrlsRef.current.has(image.url) && !failedUrls[image.url])
      .map((image) => window.setTimeout(() => {
        if (!loadedUrlsRef.current.has(image.url)) {
          failedUrlsRef.current.add(image.url);
          setFailedUrls((previous) => ({ ...previous, [image.url]: true }));
        }
      }, 8000));
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [galleryImages, failedUrls]);

  if (!gallery) return null;

  if (galleryImages.length === 0) {
    return (
      <div className="w-full min-w-0 bg-slate-900/90 border border-slate-700/70 rounded-2xl p-4 sm:p-5 shadow-xl backdrop-blur-xl">
        <div className="flex items-start justify-between gap-3 mb-3 pb-2 border-b border-slate-800">
          <div className="min-w-0 flex-1">
            <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-500/20 text-amber-300 border border-amber-500/30 inline-flex items-center gap-1">
              <ShieldAlert className="w-3.5 h-3.5" />
              Images Unavailable
            </span>
            <h3 className="text-base font-bold text-white mt-1.5 flex items-center gap-2">
              <Building2 className="w-4 h-4 text-slate-400 flex-shrink-0" />
              <span className="min-w-0 break-words">{gallery.project_name}</span>
            </h3>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800 transition-colors"
            title="Close gallery"
          >
            <X className="w-5 h-5" />
          </button>
        </div>
        <div className="flex flex-col items-center justify-center py-6 px-4 rounded-xl bg-slate-950/70 border border-slate-800 text-center text-slate-300">
          <Building2 className="w-8 h-8 mb-2 text-slate-500" />
          <p className="text-sm font-medium">
            {gallery.unavailable_reason || gallery.message || "Photos unavailable for this selection."}
          </p>
        </div>
      </div>
    );
  }

  const isCatalogIllustrative = galleryImages.some(
    (img) => ["CATALOG_ILLUSTRATIVE", "ILLUSTRATIVE_DEMO"].includes(String(img.image_mode || "").toUpperCase()) || Boolean(img.is_illustrative),
  );
  const officialImages = !isCatalogIllustrative;
  const sourcesFor = (image: PropertyImageItem) => [image.url];
  const imageLabel = isCatalogIllustrative ? "Illustrative catalog references" : "Verified official photographs";

  const handleImageError = (url: string) => {
    failedUrlsRef.current.add(url);
    setFailedUrls((prev) => ({ ...prev, [url]: true }));
  };

  return (
    <>
      <div className="w-full min-w-0 bg-slate-900/90 border border-emerald-500/30 rounded-2xl p-3 sm:p-5 shadow-2xl backdrop-blur-xl transition-all duration-300 animate-in fade-in slide-in-from-bottom-4">
        {/* Gallery Header */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 mb-4 pb-3 border-b border-slate-800">
          <div className="min-w-0 flex-1">
            <div className="flex flex-col sm:flex-row sm:items-center gap-2 min-w-0">
              <span className="px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 flex items-center gap-1">
                <Sparkles className="w-3 h-3" /> {imageLabel}
              </span>
              {gallery.city && (
                <span className="text-xs text-slate-400 flex items-start gap-1 min-w-0 break-words">
                  <MapPin className="w-3 h-3 text-emerald-400 flex-shrink-0" /> <span className="min-w-0 break-words">{gallery.locality ? `${gallery.locality}, ` : ""}{gallery.city}</span>
                </span>
              )}
            </div>
            <h3 className="text-lg font-bold text-white mt-1 flex flex-wrap items-center gap-2 min-w-0">
              <Building2 className="w-5 h-5 text-emerald-400 flex-shrink-0" />
              <span className="min-w-0 break-words">{gallery.project_name}</span>
              {gallery.developer_name && (
                <span className="w-full sm:w-auto text-sm font-normal text-slate-400 break-words">by {gallery.developer_name}</span>
              )}
            </h3>
          </div>

          <div className="flex items-center gap-2 self-end sm:self-auto flex-shrink-0">
            {gallery.official_url && (
              <a
                href={gallery.official_url}
                target="_blank"
                rel="noopener noreferrer"
                className="px-3 py-1.5 text-xs font-medium rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white transition-colors flex items-center gap-1.5 border border-slate-700"
              >
                Official Site <ExternalLink className="w-3 h-3" />
              </a>
            )}
            <button
              onClick={onClose}
              className="p-1.5 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800 transition-colors"
              title="Close gallery"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Project-linked images with an explicit provenance label */}
        <div className="grid grid-cols-2 gap-2 sm:gap-3 min-w-0">
          {galleryImages.map((img, idx) => {
            const imageSources = sourcesFor(img);
            const activeUrl = imageSources.find((url) => !failedUrls[url]);
            const hasFailed = !activeUrl;
            return (
              <div
                key={idx}
                className="group relative bg-slate-800/60 rounded-xl overflow-hidden border border-slate-700/60 hover:border-emerald-500/50 transition-all duration-200 flex flex-col"
              >
                {/* Image Container */}
                <div
                  className="relative h-44 w-full bg-slate-950 flex items-center justify-center overflow-hidden cursor-pointer"
                  onClick={() => !hasFailed && setSelectedImage({ ...img, url: activeUrl! })}
                >
                  {!hasFailed ? (
                    <img
                      src={activeUrl}
                      alt={img.description || img.disclaimer || `${img.label} image for ${gallery.project_name}`}
                      className="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
                      loading="eager"
                      onLoad={() => {
                        loadedUrlsRef.current.add(activeUrl!);
                        setLoadedUrls((previous) => ({ ...previous, [activeUrl!]: true }));
                      }}
                      onError={() => handleImageError(activeUrl!)}
                    />
                  ) : (
                    <div className="flex flex-col items-center justify-center p-4 text-center text-slate-500">
                      <Building2 className="w-8 h-8 mb-2 opacity-50" />
                      <span className="text-xs">Photos unavailable</span>
                    </div>
                  )}


                  {/* Category Pill Overlay */}
                  <div className="absolute top-2 left-2">
                    <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-900/80 text-emerald-300 backdrop-blur-md border border-emerald-500/30">
                      {img.category || `Photo ${idx + 1}`}
                    </span>
                  </div>

                  {/* Zoom Action Overlay */}
                  {!hasFailed && (
                    <div className="absolute inset-0 bg-slate-950/40 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center">
                      <span className="p-2 rounded-full bg-emerald-500/80 text-white shadow-lg transform scale-90 group-hover:scale-100 transition-transform">
                        <Maximize2 className="w-4 h-4" />
                      </span>
                    </div>
                  )}
                </div>

                {/* Caption / Label */}
                <div className="p-2.5 flex-1 flex flex-col justify-between">
                  <div className="text-xs font-medium text-slate-200 line-clamp-1">{img.label}</div>
                  {img.description && (
                    <div className="text-[11px] text-slate-400 mt-1 line-clamp-2 leading-relaxed">
                      {img.description}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Mandatory Demo Disclaimer Footer */}
        <div className="mt-4 pt-3 border-t border-slate-800/80 flex items-center justify-between text-xs text-slate-400">
          <div className="flex items-center gap-1.5 text-amber-400/90">
            <ShieldAlert className="w-3.5 h-3.5 flex-shrink-0" />
            <span>
              {officialImages
                ? gallery.disclaimer || "Verified official project images."
                : "Illustrative reference image — not a photograph of the actual property."}
            </span>
          </div>
          <span className="text-[11px] text-slate-500">Live Voice AI Visual Sync</span>
        </div>
      </div>

      {/* Lightbox / Zoom Modal */}
      {selectedImage && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4 animate-in fade-in"
          onClick={() => setSelectedImage(null)}
        >
          <div
            className="relative max-w-4xl w-full bg-slate-900 border border-slate-700 rounded-2xl overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-5 py-3 border-b border-slate-800">
              <div>
                <h4 className="text-sm font-semibold text-white">{selectedImage.label}</h4>
                <p className="text-xs text-slate-400">{gallery.project_name}</p>
              </div>
              <button
                onClick={() => setSelectedImage(null)}
                className="p-1 text-slate-400 hover:text-white rounded-lg hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="relative max-h-[70vh] bg-black flex items-center justify-center">
              <img
                src={selectedImage.url}
                alt={selectedImage.description || selectedImage.disclaimer || `${selectedImage.label} image for ${gallery.project_name}`}
                className="max-h-[70vh] w-auto object-contain"
              />
              <button type="button" aria-label="Previous image" onClick={() => {
                const current = galleryImages.findIndex((image) => image.label === selectedImage.label);
                const next = galleryImages[(current - 1 + galleryImages.length) % galleryImages.length];
                const url = sourcesFor(next).find((candidate) => !failedUrls[candidate]);
                if (url) setSelectedImage({ ...next, url });
              }} className="absolute left-3 rounded-full bg-black/60 px-3 py-2 text-white">Previous</button>
              <button type="button" aria-label="Next image" onClick={() => {
                const current = galleryImages.findIndex((image) => image.label === selectedImage.label);
                const next = galleryImages[(current + 1) % galleryImages.length];
                const url = sourcesFor(next).find((candidate) => !failedUrls[candidate]);
                if (url) setSelectedImage({ ...next, url });
              }} className="absolute right-3 rounded-full bg-black/60 px-3 py-2 text-white">Next</button>
            </div>
            <div className="px-5 py-3 bg-slate-900/90 text-xs text-slate-400 border-t border-slate-800 flex items-center justify-between">
              <span>{selectedImage.description || selectedImage.disclaimer || (officialImages ? "Verified official property photograph." : "Illustrative reference image — not a photograph of the actual property.")}</span>
              <span className="text-amber-400 font-medium text-[11px]">{officialImages ? "Verified Official Photography" : "Illustrative Reference"}</span>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
