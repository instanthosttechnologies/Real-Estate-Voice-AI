"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, ChevronDown, Search } from "lucide-react";
import {
  filterPhoneCountries,
  parsePastedPhoneInput,
  type PhoneCountry,
} from "@/lib/phone-countries";

interface CountryCodePhoneInputProps {
  country: PhoneCountry;
  onCountryChange: (country: PhoneCountry) => void;
  nationalNumber: string;
  onNationalNumberChange: (digits: string) => void;
  isValid: boolean;
  error: string | null;
  required?: boolean;
}

export function CountryCodePhoneInput({
  country,
  onCountryChange,
  nationalNumber,
  onNationalNumberChange,
  isValid,
  error,
  required = true,
}: CountryCodePhoneInputProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [highlightedIndex, setHighlightedIndex] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const filtered = useMemo(() => filterPhoneCountries(search), [search]);

  useEffect(() => {
    if (!open) return;
    setHighlightedIndex(0);
    const timer = setTimeout(() => searchInputRef.current?.focus(), 0);
    const handleOutsideClick = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handleOutsideClick);
    };
  }, [open]);

  useEffect(() => {
    setHighlightedIndex(0);
  }, [search]);

  const handleSelectCountry = (next: PhoneCountry) => {
    onCountryChange(next);
    setOpen(false);
    setSearch("");
  };

  const handleDropdownKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlightedIndex((prev) => Math.min(prev + 1, Math.max(0, filtered.length - 1)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlightedIndex((prev) => Math.max(prev - 1, 0));
    } else if (e.key === "Enter" && filtered[highlightedIndex]) {
      e.preventDefault();
      handleSelectCountry(filtered[highlightedIndex]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false);
    }
  };

  const handleNumberChange = (raw: string) => {
    if (raw.trim().startsWith("+") || raw.trim().startsWith("00")) {
      const parsed = parsePastedPhoneInput(raw, country);
      if (parsed.country.code !== country.code) {
        onCountryChange(parsed.country);
      }
      onNationalNumberChange(parsed.nationalDigits);
      return;
    }
    const cleaned = raw.replace(/[^\d\s-]/g, "");
    const digitsOnly = cleaned.replace(/\D/g, "");
    const dialDigits = country.dialCode.slice(1);
    if (
      digitsOnly.startsWith(dialDigits) &&
      digitsOnly.length > country.maxDigits &&
      digitsOnly.length - dialDigits.length >= country.minDigits
    ) {
      onNationalNumberChange(digitsOnly.slice(dialDigits.length));
      return;
    }
    onNationalNumberChange(cleaned);
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    const pasted = e.clipboardData.getData("text");
    if (pasted && (pasted.includes("+") || pasted.trim().startsWith("00"))) {
      e.preventDefault();
      const parsed = parsePastedPhoneInput(pasted, country);
      if (parsed.country.code !== country.code) {
        onCountryChange(parsed.country);
      }
      onNationalNumberChange(parsed.nationalDigits);
    }
  };

  return (
    <div ref={containerRef} className="relative mt-1 w-full">
      <div className="flex w-full items-stretch rounded-lg border border-slate-300 bg-white focus-within:border-sky-600 focus-within:ring-1 focus-within:ring-sky-600">
        <button
          type="button"
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-label={`Select country calling code. Currently ${country.name} ${country.dialCode}`}
          onClick={() => setOpen((prev) => !prev)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setOpen(false);
          }}
          className="flex shrink-0 items-center gap-1 rounded-l-lg border-r border-slate-200 bg-slate-50 px-2.5 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-100 focus:outline-none max-w-[44%] sm:max-w-[165px]"
          data-country-selector-button="true"
        >
          <span className="truncate">{country.name}</span>
          <span className="shrink-0 font-semibold text-sky-700">{country.dialCode}</span>
          <ChevronDown size={15} className="shrink-0 text-slate-500" aria-hidden="true" />
        </button>

        <div className="relative flex-1 min-w-0">
          <input
            type="tel"
            inputMode="tel"
            autoComplete="tel-national"
            required={required}
            value={nationalNumber}
            onChange={(e) => handleNumberChange(e.target.value)}
            onPaste={handlePaste}
            placeholder={country.placeholder || "Enter mobile number"}
            aria-label="Mobile number"
            aria-invalid={Boolean(error)}
            className="block w-full rounded-r-lg border-0 bg-transparent px-3 py-2.5 pr-9 text-sm sm:text-base font-normal text-slate-900 placeholder:text-slate-400 focus:outline-none"
          />
          {isValid && (
            <CheckCircle2
              size={18}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-sky-600"
              aria-label="Phone number format valid"
              data-valid-tick="phone"
            />
          )}
        </div>
      </div>

      {open && (
        <div
          className="absolute left-0 right-0 z-50 mt-1.5 rounded-xl border border-slate-200 bg-white shadow-xl overflow-hidden"
          role="dialog"
          aria-label="Country calling code selector"
          data-country-dropdown="true"
        >
          <div className="flex items-center gap-2 border-b border-slate-200 bg-slate-50 px-3 py-2">
            <Search size={15} className="shrink-0 text-slate-400" aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={handleDropdownKeyDown}
              placeholder="Search country or code (e.g. India, +81)"
              aria-label="Search country name or dialing code"
              className="w-full bg-transparent text-sm font-normal text-slate-900 placeholder:text-slate-400 focus:outline-none"
            />
          </div>
          <ul
            ref={listRef}
            role="listbox"
            aria-label="Countries and calling codes"
            className="max-h-56 overflow-y-auto overscroll-contain divide-y divide-slate-100"
          >
            {filtered.length === 0 ? (
              <li className="px-3 py-3 text-sm font-normal text-slate-500">
                No matching countries found.
              </li>
            ) : (
              filtered.map((item, idx) => {
                const isSelected = item.code === country.code;
                const isHighlighted = idx === highlightedIndex;
                return (
                  <li
                    key={item.code}
                    role="option"
                    aria-selected={isSelected}
                    onMouseEnter={() => setHighlightedIndex(idx)}
                    onClick={() => handleSelectCountry(item)}
                    className={`flex cursor-pointer items-center justify-between gap-2 px-3 py-2.5 text-sm transition ${
                      isSelected
                        ? "bg-sky-50 font-semibold text-sky-900"
                        : isHighlighted
                        ? "bg-slate-100 font-normal text-slate-900"
                        : "font-normal text-slate-800 hover:bg-slate-50"
                    }`}
                  >
                    <span className="truncate">{item.name}</span>
                    <span className="shrink-0 font-mono text-xs font-semibold text-slate-600">
                      {item.dialCode}
                    </span>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}

      {error && (
        <p role="alert" className="mt-1 text-xs font-normal text-red-700">
          {error}
        </p>
      )}
    </div>
  );
}
