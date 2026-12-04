# Optional local representative property images

No photos are bundled here. To use an image you own or are permitted to host,
place WebP files under the canonical project ID with one of these role names:

```text
public/property-images/<Project_ID>/exterior_front.webp
public/property-images/<Project_ID>/exterior_second.webp
public/property-images/<Project_ID>/interior_living.webp
public/property-images/<Project_ID>/interior_bedroom.webp
```

Use the exact `Project_ID` and role from the workbook's `Property_Images` sheet.
The catalogue uses `exterior_front.webp`; the gallery maps each role to its
matching slot. If a local file is absent or cannot load, the existing workbook
image URL is tried, then the clean unavailable-image placeholder is shown.
Local photos are still labelled **Representative Image** unless an image set
has separately passed the application's official-image verification policy.

Do not use scraped or unlicensed photos, and do not rename an image to imply it
belongs to a different project. Adding image files is a separate content change;
this folder contains no copied or downloaded photos.
