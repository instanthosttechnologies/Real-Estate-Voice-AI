export interface CatalogueProperty extends Record<string, any> {
  project_id: string;
  project_name: string;
}

const recordAttributes = (property: any) => property?.raw_attributes || property || {};

export function getCanonicalProjectId(property: any): string | null {
  const attrs = recordAttributes(property);
  const id = property?.project_id || property?.Project_ID || attrs.Project_ID;
  return typeof id === "string" && id.trim() ? id.trim() : null;
}

function isPublishedVerified(property: any): boolean {
  const attrs = recordAttributes(property);
  const status = String(property?.verification_status ?? attrs.Verification_Status ?? "").trim().toLowerCase();
  const publish = property?.publish_to_ai ?? attrs.Publish_To_AI;
  return status === "verified" && (publish === true || String(publish).toLowerCase() === "true");
}

export function normalizeActualProjectRecommendations(
  records: any[],
  showAll = false,
): CatalogueProperty[] {
  if (!Array.isArray(records)) return [];
  const byProjectId = new Map<string, CatalogueProperty>();

  for (const record of records) {
    const attrs = recordAttributes(record);
    const recordType = String(record?.record_type ?? attrs.Record_Type ?? "")
      .trim()
      .toLowerCase()
      .replace(/[ -]+/g, "_");
    if (recordType !== "actual_project") continue;
    const isDemoPreview = record?.is_demo_preview === true;
    // Unpublished workbook records are accepted only when the Development API
    // explicitly marks them as previews. This prevents incomplete/older events
    // from appearing as genuine customer listings.
    if (!isPublishedVerified(record) && !isDemoPreview) continue;

    const projectId = getCanonicalProjectId(record);
    const projectName = record?.project_name || record?.Project_Name || attrs.Project_Name;
    if (!projectId || typeof projectName !== "string" || !projectName.trim()) continue;

    const current = byProjectId.get(projectId);
    const merged: CatalogueProperty = {
      ...(current || {}),
      ...record,
      project_id: projectId,
      project_name: projectName.trim(),
      developer_name: record?.developer_name || record?.consultant_name || attrs.Developer_Name || attrs.Consultant_Name,
      consultant_name: record?.consultant_name || attrs.Consultant_Name,
      city: record?.city || attrs.City,
      state: record?.state || attrs.State,
      locality: record?.locality || attrs.Locality,
      full_address: record?.full_address || attrs.Full_Address,
      property_category: record?.property_category || attrs.Property_Category || attrs.Primary_Category,
      project_type: record?.project_type || attrs.Project_Type || attrs.Property_Type,
      configuration: record?.configuration || attrs.Configuration || attrs.BHK_Options || attrs.Featured_BHK || attrs.Available_BHK_List,
      verification_status: record?.verification_status || attrs.Verification_Status,
      publish_to_ai: record?.publish_to_ai ?? attrs.Publish_To_AI,
      is_demo_preview: isDemoPreview,
      is_updated_catalog: Boolean(record?.is_updated_catalog),
      listing_disclaimer: isDemoPreview
        ? record?.listing_disclaimer || "Unverified Development demo preview. This is not a published or confirmed available listing."
        : record?.listing_disclaimer,
      image_mode: record?.image_mode || record?.images?.mode || attrs.Image_Mode,
      image_verification_status:
        record?.image_verification_status || record?.images?.verification_status || attrs.Image_Verification_Status,
      image_source: record?.image_source || record?.images?.source || attrs.Image_Source,
      verified_key_features: isPublishedVerified(record)
        ? record?.verified_key_features || record?.key_features || attrs.Key_Features || attrs.Key_Specifications
        : undefined,
      verified_amenities: isPublishedVerified(record)
        ? record?.verified_amenities || record?.amenities || attrs.Online_Confirmed_Amenities || attrs.Amenities
        : undefined,
      nearby_facilities: Array.isArray(record?.nearby_facilities)
        ? record.nearby_facilities
        : Array.isArray(attrs.Nearby_Facilities)
          ? attrs.Nearby_Facilities
          : [],
      nearby_facilities_disclosure:
        record?.nearby_facilities_disclosure || undefined,
      offer_details: isPublishedVerified(record)
        ? record?.offer_details || attrs.Offer_Details
        : undefined,
      offer_discount_pct: record?.offer_discount_pct ?? attrs.Offer_Discount_Pct,
      exact_price_inr: record?.exact_price_inr ?? (record?.is_updated_catalog && record?.price_for_requested_bhk !== false ? record?.price : undefined),
      exact_price_verified: record?.exact_price_verified === true,
      price_for_requested_bhk: record?.price_for_requested_bhk,
      featured_bhk_price_note: record?.featured_bhk_price_note,
      price_formatted: record?.price_formatted || attrs.Price_Formatted,
      official_url: isPublishedVerified(record)
        ? record?.official_url || record?.official_project_page_url || attrs.Official_Project_Page_URL
        : undefined,
      voice_safe_summary: isPublishedVerified(record)
        ? record?.voice_safe_summary || attrs.Voice_Safe_Summary
        : undefined,
    };

    const verifiedConfigurations = record?.verified_configurations || attrs.Verified_Configurations || [];
    const exactConfiguration = Array.isArray(verifiedConfigurations)
      ? verifiedConfigurations.find((configuration: any) => {
          const min = Number(configuration?.verified_min_price_inr ?? configuration?.Verified_Min_Price_INR);
          const max = Number(configuration?.verified_max_price_inr ?? configuration?.Verified_Max_Price_INR);
          return (
            isPublishedVerified(record) &&
            (configuration?.publish_to_ai === true || configuration?.Publish_To_AI === true) &&
            Number.isFinite(min) && min > 0 && min === max
          );
        })
      : undefined;
    if (exactConfiguration) {
      merged.exact_price_inr = Number(
        exactConfiguration.verified_min_price_inr ?? exactConfiguration.Verified_Min_Price_INR,
      );
      merged.exact_price_verified = true;
      merged.exact_price_configuration =
        exactConfiguration.configuration_description || exactConfiguration.Configuration_Description;
    }

    // The first full record is authoritative; later streaming echoes for the same
    // canonical ID must not replace its name or richer metadata.
    byProjectId.set(projectId, current ? { ...merged, ...current } : merged);
  }

  const normalized = Array.from(byProjectId.values());
  return showAll ? normalized : normalized.slice(0, 3);
}

export function mergeKnownProjectMetadata(
  existing: CatalogueProperty[],
  updates: any[],
): CatalogueProperty[] {
  const byProjectId = new Map(existing.map((property) => [property.project_id, property]));
  const eligibleUpdates = updates.map((update) => {
    const current = byProjectId.get(getCanonicalProjectId(update) || "");
    if (!current) return update;
    // Compact streaming echoes may omit publication metadata. Inherit the
    // already-known status only for an existing canonical project ID.
    return {
      ...update,
      verification_status: current.verification_status,
      publish_to_ai: current.publish_to_ai,
      is_demo_preview: current.is_demo_preview,
      listing_disclaimer: current.listing_disclaimer,
    };
  });
  for (const update of normalizeActualProjectRecommendations(eligibleUpdates, true)) {
    const current = byProjectId.get(update.project_id);
    if (current) {
      const populatedUpdates = Object.fromEntries(
        Object.entries(update).filter(([, value]) => value !== undefined && value !== null && value !== ""),
      );
      byProjectId.set(update.project_id, { ...current, ...populatedUpdates });
    }
  }
  return Array.from(byProjectId.values());
}

export function getPropertyImageUrl(property: CatalogueProperty): string | null {
  return getPropertyImageUrls(property)[0] || null;
}

export function getPropertyImageUrls(property: CatalogueProperty): string[] {
  if (property.is_updated_catalog === true) {
    const images = Array.isArray(property.images) ? property.images : [];

    const frontImages = images.filter((image: any) =>
      image.project_id === property.project_id &&
      String(image.category || "").toLowerCase() === "front_elevation" &&
      image.url === property.front_elevation_url &&
      isApprovedIllustrativePropertyImage({
        ...image,
        is_illustrative: true,
      })
    );

    return Array.from(new Set<string>(
      frontImages.map((image: any) => String(image.url))
    ));
  }

  if (!isVerifiedOfficialPropertyPhoto(property)) return [];
  const images = Array.isArray(property.images) ? property.images : [];
  return Array.from(new Set(images
    .filter((image: any) => isVerifiedOfficialPropertyPhoto(image))
    .map((image: any) => image.url)
    .filter((url: unknown): url is string => typeof url === "string" && /^https?:\/\//i.test(url))));
}

export function isVerifiedOfficialPropertyPhoto(data: any): boolean {
  const mode = String(data?.image_mode ?? data?.Image_Mode ?? "").trim().toUpperCase();
  const status = String(data?.image_verification_status ?? data?.Image_Verification_Status ?? "").trim().toUpperCase();
  return ["OFFICIAL", "OFFICIAL_VERIFIED", "VERIFIED_OFFICIAL"].includes(mode) &&
    ["VERIFIED", "APPROVED", "VERIFIED_OFFICIAL"].includes(status);
}


export function isApprovedIllustrativePropertyImage(data: any): boolean {
  const mode = String(
    data?.image_mode ?? data?.Image_Mode ?? ""
  ).trim().toUpperCase();

  const status = String(
    data?.image_verification_status ??
    data?.Image_Verification_Status ?? ""
  ).trim().toUpperCase();

  const category = String(
    data?.category ?? data?.Image_Category ?? ""
  ).trim().toLowerCase();

  const url = String(
    data?.url ?? data?.Image_URL ?? ""
  ).trim();

  if (
    !["CATALOG_ILLUSTRATIVE", "ILLUSTRATIVE_DEMO"].includes(mode) ||
    status !== "APPROVED_ILLUSTRATIVE" ||
    data?.is_illustrative !== true ||
    !["front_elevation", "exterior", "interior", "amenity"].includes(category)
  ) {
    return false;
  }

  if (
    category === "front_elevation" &&
    /^\/property-images\/apartments\/[a-z0-9-]+\.jpg$/.test(url)
  ) {
    return true;
  }

  try {
    const parsed = new URL(url);

    return parsed.protocol === "https:" &&
      parsed.hostname === "images.unsplash.com" &&
      !parsed.username &&
      !parsed.password &&
      !parsed.port;

  } catch {
    return false;
  }
}

export function isVerifiedOfficialImageSet(data: any): boolean {
  const mode = String(data?.image_mode ?? data?.Image_Mode ?? "").trim().toUpperCase();
  const status = String(
    data?.image_verification_status ?? data?.Image_Verification_Status ?? "",
  ).trim().toUpperCase();
  if (["CATALOG_ILLUSTRATIVE", "ILLUSTRATIVE_DEMO"].includes(mode) &&
      (status === "APPROVED_ILLUSTRATIVE" || (status === "APPROVED_ILLUSTRATIVE_LOCAL" && data?.is_illustrative === true))) {
    return true;
  }
  return ["OFFICIAL", "OFFICIAL_VERIFIED", "VERIFIED_OFFICIAL"].includes(mode) &&
    ["VERIFIED", "APPROVED", "VERIFIED_OFFICIAL"].includes(status);
}

const LOCAL_ILLUSTRATIVE_AMENITY_PATH = /^\/property-images\/amenities\/(clubhouse|jogging-track|yoga-studio|cctv-security|covered-parking|truck-parking|loading-dock|power-backup|co-working-lounge|conference-hall|swimming-pool|children-play-area|fire-safety|food-court|green-buffer|gym|landscaped-garden)\/\1\.(?:webp|svg)$/;

export function isApprovedLocalIllustrativeAmenityImage(data: any): boolean {
  const mode = String(data?.image_mode ?? data?.Image_Mode ?? "").trim().toUpperCase();
  const status = String(data?.image_verification_status ?? data?.Image_Verification_Status ?? "").trim().toUpperCase();
  const url = String(data?.url ?? data?.Image_URL ?? "");
  return mode === "ILLUSTRATIVE_DEMO" &&
    status === "APPROVED_ILLUSTRATIVE_LOCAL" &&
    data?.is_illustrative === true &&
    String(data?.category ?? "").toLowerCase() === "amenity" &&
    LOCAL_ILLUSTRATIVE_AMENITY_PATH.test(url);
}

export function getVerifiedPropertyFeatures(property: CatalogueProperty): string[] {
  if (!isPublishedVerified(property)) return [];
  const candidates = [property.verified_key_features, property.verified_amenities]
    .flatMap((value) => (Array.isArray(value) ? value : typeof value === "string" ? value.split(/[;\n•]+/) : []))
    .flatMap((value) => {
      const feature = String(value).trim();
      return feature.length > 150 ? feature.split(/(?<=[.!?])\s+(?=[A-Z0-9])/) : [feature];
    })
    .map((value) => String(value).trim())
    .filter(Boolean);
  return Array.from(new Set(candidates))
    .slice(0, 3)
    .map((feature) => (feature.length > 90 ? `${feature.slice(0, 87).trimEnd()}…` : feature));
}

export function formatExactInrPrice(property: CatalogueProperty): string | null {
  const price = Number(property.exact_price_inr);
  if (property.exact_price_verified !== true || !Number.isFinite(price) || price <= 0) return null;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(price);
}

export function formatIndicativeDemoPrice(property: CatalogueProperty): string | null {
  const minimum = Number(property.indicative_demo_price_min_inr);
  const maximum = Number(property.indicative_demo_price_max_inr);
  if (!Number.isFinite(minimum) || minimum <= 0 || !Number.isFinite(maximum) || maximum < minimum) return null;
  const formatter = new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  });
  const low = formatter.format(minimum);
  return minimum === maximum ? low : `${low} – ${formatter.format(maximum)}`;
}
