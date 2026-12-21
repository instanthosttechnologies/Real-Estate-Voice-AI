import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  formatExactInrPrice,
  formatIndicativeDemoPrice,
  getCanonicalProjectId,
  getPropertyImageUrl,
  getPropertyImageUrls,
  getVerifiedPropertyFeatures,
  isVerifiedOfficialImageSet,
  isVerifiedOfficialPropertyPhoto,
  isApprovedLocalIllustrativeAmenityImage,
  mergeKnownProjectMetadata,
  normalizeActualProjectRecommendations,
} from "../src/lib/property-catalogue.ts";

const runTest = (name, callback) => {
  callback();
  console.log(`[PASS] ${name}`);
};

runTest("Catalogue normalizes only canonical Actual_Project records and deduplicates events", () => {
  const actual = {
    Project_ID: "PRJ_010",
    Project_Name: "Lodha Amara",
    Record_Type: "Actual_Project",
    Developer_Name: "Lodha",
    Property_Category: "Residential",
    Image_Mode: "DEMO_REPRESENTATIVE",
    is_demo_preview: true,
    listing_disclaimer: "Unverified Development demo preview. This is not a published or confirmed available listing.",
  };
  const normalized = normalizeActualProjectRecommendations([
    actual,
    { ...actual, Project_Name: "duplicate event title" },
    { ...actual, Project_ID: "PRJ_SUMMARY", Record_Type: "Portfolio_Summary" },
    { ...actual, Project_ID: "", Record_Type: "Actual_Project" },
  ]);
  assert.strictEqual(normalized.length, 1);
  assert.strictEqual(normalized[0].project_id, "PRJ_010");
  assert.strictEqual(normalized[0].project_name, "Lodha Amara");
  assert.strictEqual(getCanonicalProjectId({ raw_attributes: actual }), "PRJ_010");
  assert.strictEqual(getCanonicalProjectId({ project_name: "No ID" }), null);

  const merged = mergeKnownProjectMetadata(normalized, [
    { project_id: "PRJ_010", record_type: "Actual_Project", project_name: "Lodha Amara", locality: "Thane" },
    { project_id: "PRJ_011", record_type: "Actual_Project", project_name: "Unexpected extra" },
  ]);
  assert.strictEqual(merged.length, 1, "Compact and full search events must not duplicate or add unrelated cards");
  assert.strictEqual(merged[0].locality, "Thane");
});

runTest("Catalogue reveals only verified published features and exact approved INR prices", () => {
  const unpublished = normalizeActualProjectRecommendations([{
    project_id: "PRJ_020",
    project_name: "Example Project",
    record_type: "Actual_Project",
    verification_status: "Needs Verification",
    publish_to_ai: false,
    verified_key_features: "Unverified feature",
    verified_configurations: [{
      configuration_description: "3 BHK",
      verified_min_price_inr: 25000000,
      verified_max_price_inr: 25000000,
      publish_to_ai: true,
    }],
  }]);
  assert.strictEqual(unpublished.length, 0, "Unpublished records must not appear without an explicit Development preview flag");

  const preview = normalizeActualProjectRecommendations([{
    project_id: "PRJ_PREVIEW",
    project_name: "Development Preview Project",
    record_type: "Actual_Project",
    verification_status: "Needs Verification",
    publish_to_ai: false,
    is_demo_preview: true,
    indicative_demo_price_min_inr: 42500000,
    indicative_demo_price_max_inr: 50750000,
    verified_key_features: "Unverified feature",
    listing_disclaimer: "Unverified Development demo preview. This is not a published or confirmed available listing.",
  }])[0];
  assert.strictEqual(preview.is_demo_preview, true);
  assert.match(preview.listing_disclaimer, /not a published or confirmed available listing/i);
  assert.strictEqual(formatIndicativeDemoPrice(preview), "\u20b94,25,00,000 – \u20b95,07,50,000");
  assert.deepStrictEqual(getVerifiedPropertyFeatures(preview), []);
  assert.strictEqual(formatExactInrPrice(preview), null);
  assert.strictEqual(formatIndicativeDemoPrice({
    indicative_demo_price_min_inr: 42500000,
    indicative_demo_price_max_inr: 50750000,
  }), "\u20b94,25,00,000 – \u20b95,07,50,000");
  assert.strictEqual(formatIndicativeDemoPrice({
    indicative_demo_price_min_inr: 0,
    indicative_demo_price_max_inr: 50750000,
  }), null);
  assert.strictEqual(formatIndicativeDemoPrice({
    indicative_demo_price_min_inr: 42500000,
    indicative_demo_price_max_inr: 42500000,
  }), "\u20b94,25,00,000");

  const verified = normalizeActualProjectRecommendations([{
    project_id: "PRJ_021",
    project_name: "Verified Project",
    record_type: "Actual_Project",
    verification_status: "Verified",
    publish_to_ai: true,
    verified_key_features: "3- and 4-bedroom residences; Landscaped gardens; Clubhouse",
    verified_configurations: [{
      configuration_description: "3 BHK",
      verified_min_price_inr: 25000000,
      verified_max_price_inr: 25000000,
      publish_to_ai: true,
    }],
  }])[0];
  assert.deepStrictEqual(getVerifiedPropertyFeatures(verified), [
    "3- and 4-bedroom residences", "Landscaped gardens", "Clubhouse",
  ]);
  assert.strictEqual(formatExactInrPrice(verified), "₹2,50,00,000");
});

runTest("Catalogue rejects repeated representative assets and accepts only verified official project images", () => {
  const representative = normalizeActualProjectRecommendations([{
    project_id: "PRJ_030",
    project_name: "Image Project",
    record_type: "Actual_Project",
    is_demo_preview: true,
    image_mode: "DEMO_REPRESENTATIVE",
    image_urls: ["https://images.example.test/shared-stock.jpg"],
  }])[0];
  assert.strictEqual(getPropertyImageUrl(representative), null);
  assert.deepStrictEqual(getPropertyImageUrls({
    image_mode: "OFFICIAL_VERIFIED",
    image_verification_status: "VERIFIED_OFFICIAL",
    images: [
      { url: "https://images.example.test/PRJ_031/front.jpg", project_id: "PRJ_031", image_mode: "OFFICIAL_VERIFIED", image_verification_status: "VERIFIED_OFFICIAL" },
      { url: "https://images.example.test/shared-stock.jpg", project_id: "PRJ_031", image_mode: "DEMO_REPRESENTATIVE", image_verification_status: "VERIFIED_DEMO_REPRESENTATIVE" },
    ],
  }), ["https://images.example.test/PRJ_031/front.jpg"]);
  assert.strictEqual(isVerifiedOfficialImageSet(representative), false);
  assert.strictEqual(isVerifiedOfficialImageSet({
    image_mode: "OFFICIAL_VERIFIED",
    image_verification_status: "VERIFIED_OFFICIAL",
  }), true);
  assert.strictEqual(getPropertyImageUrl(normalizeActualProjectRecommendations([{
    project_id: "PRJ_032", project_name: "No Image", record_type: "Actual_Project", is_demo_preview: true,
  }])[0]), null);
});

runTest("Recommendations use compact photo-first cards and open the selected property's gallery", () => {
  const testDir = path.dirname(fileURLToPath(import.meta.url));
  const page = fs.readFileSync(path.join(testDir, "../src/app/customer/page.tsx"), "utf8");
  assert(page.includes('data-inline-catalogue="true"'));
  assert(page.includes('data-inline-property="true"'));
  assert(!page.includes('id="recommended-property-catalogue"'), "No competing catalogue section may appear below the conversation");
  assert(page.indexOf("transcripts.map((entry)") < page.indexOf('data-inline-catalogue="true"'));
  assert(page.includes("attachRichPartToAssistantTurn(updated, queued.part, currentTurn?.id"));
  assert(page.includes('kind: "property" as const, property, gallery, returnProperties: part.properties'));
  assert(page.includes("pendingRichPartsRef.current"));
  assert(page.includes("Load more properties"));
  assert(page.includes("Price on request"), "Do not invent a price when no verified price is available");
  assert(!page.includes("truncate text-sm font-semibold text-slate-950"), "Full property names must wrap");
  assert(!page.includes("Indicative"), "Cards must not show unverified indicative prices");
  assert(page.includes("data?.project_id !== projectId"), "Card photos must come from the matching property ID");
  assert(page.includes("Back to properties"), "The gallery must return to its source catalogue");
  assert(!page.includes('type="checkbox" checked={selectedPropertyIds.has(projectId)}'), "Property cards must not contain checkboxes");
  assert(page.includes("Unverified preview listings; availability is not confirmed."), "Preview collections must carry one discreet availability notice");
  assert(page.includes("handleSelectRecommendedProperty(property, false)"));
  assert(!page.includes("onPropertyRecommendations:"), "Cards must use one structured search result");
  const voiceClient = fs.readFileSync(path.join(testDir, "../src/lib/voice-client.ts"), "utf8");
  assert(!voiceClient.includes('case "property_recommendations"'), "Do not consume a second recommendation list");
  assert(!voiceClient.includes('case "show_property_gallery"'), "Gallery updates must use the matching tool result once");
  assert(voiceClient.includes('this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)'), "Rapid starts must not create duplicate sockets");
  assert(voiceClient.includes("socket.onmessage = null"), "Closed sessions must not deliver stale transcript events");
  const orchestrator = fs.readFileSync(path.join(testDir, "../../backend/app/services/voice/orchestrator.py"), "utf8");
  assert(!orchestrator.includes('"type": "property_recommendations"'), "The backend must not dispatch a parallel property list");
  assert(!orchestrator.includes('"type": "show_property_gallery"'), "The backend must not duplicate the gallery tool result");
  const gallery = fs.readFileSync(path.join(testDir, "../src/components/PropertyImageGallery.tsx"), "utf8");
  assert(gallery.includes("image.project_id === projectId"), "A gallery may contain only images linked to its property ID");
  assert(gallery.includes("isVerifiedOfficialPropertyPhoto(image)"), "Remote gallery URLs must be verified official photographs");
  assert(!gallery.includes("getLocalRepresentativeImageUrl"), "Do not synthesize or guess image paths");
  assert(gallery.includes('className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 sm:gap-3 min-w-0"'));
  assert(gallery.includes('aria-label="Next image"'));
  assert(gallery.includes('aria-label="Previous image"'));
  assert(gallery.includes("Photos unavailable"));
  assert(!gallery.includes("<ImageIcon"), "Unavailable gallery photos must use a clean property placeholder");
});

runTest("Authorized verified-image fixture stays project scoped and gallery controls return to the inline cards", () => {
  const fixtureProjectId = "PRJ_FIXTURE_015";
  const galleryFixture = {
    project_id: fixtureProjectId,
    images: [
      { project_id: fixtureProjectId, url: "https://images.example.test/fixture/exterior.jpg", image_mode: "OFFICIAL_VERIFIED", image_verification_status: "VERIFIED_OFFICIAL" },
      { project_id: "PRJ_OTHER", url: "https://images.example.test/fixture/other.jpg", image_mode: "OFFICIAL_VERIFIED", image_verification_status: "VERIFIED_OFFICIAL" },
      { project_id: fixtureProjectId, url: "https://images.example.test/fixture/demo.jpg", image_mode: "DEMO_REPRESENTATIVE", image_verification_status: "VERIFIED_DEMO_REPRESENTATIVE" },
    ],
  };
  const renderedFixtureImages = galleryFixture.images.filter((image) => image.project_id === galleryFixture.project_id && isVerifiedOfficialImageSet(image));
  assert.strictEqual(renderedFixtureImages.length, 1, "Only a verified image for the selected canonical Project_ID can enter its gallery");

  const testDir = path.dirname(fileURLToPath(import.meta.url));
  const page = fs.readFileSync(path.join(testDir, "../src/app/customer/page.tsx"), "utf8");
  const gallery = fs.readFileSync(path.join(testDir, "../src/components/PropertyImageGallery.tsx"), "utf8");
  assert(page.includes('response?.project_id === projectId ? response : undefined'), "Opening a card must reject gallery data for a different Project_ID");
  assert(page.includes('kind: "property" as const, property, gallery, returnProperties: part.properties'), "Opening a card must attach its matching gallery inside the assistant response");
  assert(page.includes("Back to properties"), "Closing the inline gallery must return to its originating recommendation cards");
  assert(gallery.includes('title="Close gallery"') && gallery.includes("onClick={onClose}"), "Gallery close control must invoke its return callback");
});

runTest("Updated 200-property catalog cards preserve ID, exact price, amenities, offers, images, and session-end visibility", () => {
  const catalogRecord = {
    project_id: "BM-0001",
    project_name: "Westbrook Haven",
    record_type: "Actual_Project",
    verification_status: "Verified",
    publish_to_ai: true,
    is_updated_catalog: true,
    city: "Chennai",
    state: "Tamil Nadu",
    locality: "Sholinganallur",
    full_address: "No. 15, Lakebrook Avenue, Sholinganallur, Chennai, Tamil Nadu 600119, India",
    property_category: "Residential",
    project_type: "Apartment",
    configuration: "1 BHK, 2 BHK, 3 BHK",
    price: 11200000,
    exact_price_inr: 11200000,
    exact_price_verified: true,
    verified_key_features: "RCC-framed structure; vitrified tile flooring",
    verified_amenities: "Swimming Pool; Gym",
    offer_details: "5% introductory pricing on indicative base price",
    image_mode: "CATALOG_ILLUSTRATIVE",
    image_verification_status: "APPROVED_ILLUSTRATIVE",
    images: [
      { project_id: "BM-0001", label: "Exterior View 1", url: "https://images.unsplash.com/photo-1486406146926-c627a92ad1ab?auto=format&fit=crop&w=1200&q=80", image_mode: "CATALOG_ILLUSTRATIVE", image_verification_status: "APPROVED_ILLUSTRATIVE" },
    ],
  };
  const normalized = normalizeActualProjectRecommendations([catalogRecord, { ...catalogRecord }], false);
  assert.strictEqual(normalized.length, 1, "Duplicate BM-0001 recommendations must be deduplicated");
  assert.strictEqual(normalized[0].project_id, "BM-0001");
  assert.strictEqual(formatExactInrPrice(normalized[0]), "₹1,12,00,000");
  assert.strictEqual(normalized[0].verified_amenities, "Swimming Pool; Gym");
  assert.strictEqual(normalized[0].offer_details, "5% introductory pricing on indicative base price");
  assert.strictEqual(getPropertyImageUrl(normalized[0]), null, "Unverified remote workbook illustrations are not used as property photos");
});

console.log("Property catalogue regression tests: 6 passed, 0 failed");




runTest("Explicitly approved local Development illustrative images can render in gallery", () => {
  const galleryImage = {
    project_id: "BM-0015",
    image_mode: "ILLUSTRATIVE_DEMO",
    image_verification_status: "APPROVED_ILLUSTRATIVE",
    is_illustrative: true,
    url: "https://images.unsplash.com/photo-demo",
  };
  assert.equal(isVerifiedOfficialImageSet(galleryImage), true);
  assert.equal(isVerifiedOfficialImageSet({...galleryImage, image_verification_status: "IMAGE_UNAVAILABLE"}), false);
  assert.equal(isVerifiedOfficialImageSet({...galleryImage, image_mode: "DEMO_REPRESENTATIVE"}), false);
  const local = {
    ...galleryImage,
    category: "amenity",
    image_verification_status: "APPROVED_ILLUSTRATIVE_LOCAL",
    url: "/property-images/amenities/clubhouse/clubhouse.svg",
  };
  assert.equal(isApprovedLocalIllustrativeAmenityImage(local), true);
  assert.equal(isApprovedLocalIllustrativeAmenityImage({...local, url: "/property-images/../../secret.svg"}), false);
  assert.equal(isApprovedLocalIllustrativeAmenityImage({...local, url: "/property-images/amenities/yoga-studio/clubhouse.svg"}), false);
});
