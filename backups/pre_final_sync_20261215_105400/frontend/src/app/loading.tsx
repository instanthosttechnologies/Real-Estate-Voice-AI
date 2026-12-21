import React from "react";

export default function Loading() {
  return (
    <div className="bm-estate-world min-h-[calc(100vh-4rem)] flex items-center justify-center px-4">
      <div className="bg-white/85 backdrop-blur-md border border-white/90 shadow-xl rounded-2xl px-8 py-6 flex flex-col items-center space-y-3">
        <div className="w-8 h-8 rounded-full border-3 border-sky-600 border-t-transparent animate-spin" />
        <p className="text-sm font-semibold text-slate-700">Loading BrainMagic Real Estate...</p>
      </div>
    </div>
  );
}
