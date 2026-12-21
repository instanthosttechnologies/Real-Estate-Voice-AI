# Development property image policy

Unverified workbook-linked remote image URLs are not displayed as property photographs. The 1,600 references in the supplied workbook remain unprobed/content-unverified and have no supplied license evidence. Exterior/interior references are therefore not treated as approved images.

Original Development demo amenity artwork is stored in `amenities/<category>/<category>.svg`. Each illustration is explicitly labeled as illustrative, never as an actual property photograph, and can be returned only if the selected catalog record lists that amenity. The backend and frontend both restrict this support to the explicit local category allowlist. See `amenities/ASSET_MANIFEST.md` and `MISSING_AMENITY_IMAGE_REPORT.md` for provenance and coverage.

For property-specific photographs, use content you own or are permitted to host and complete the application's official-image verification process. Do not rename an image to imply it belongs to a different project or use an unlicensed external source as a fallback.
