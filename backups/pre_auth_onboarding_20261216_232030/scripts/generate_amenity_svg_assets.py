"""Generate original, clearly illustrative demo amenity artwork (no external sources)."""
from pathlib import Path
from html import escape

ROOT = Path(__file__).resolve().parents[1] / "frontend" / "public" / "property-images" / "amenities"
DISCLAIMER = "Illustrative reference image — not a photograph of the actual property."
CATEGORIES = {
    "clubhouse": ("Clubhouse", "#c084fc", '<path d="M180 192h600v300H180z" fill="#f3e8ff"/><path d="M145 205 480 55l335 150" fill="#7e22ce"/><path d="M260 250h190v150H260zm250 0h190v150H510z" fill="#a855f7"/><path d="M400 385h160v107H400z" fill="#6b21a8"/><path d="M120 500h720" stroke="#7e22ce" stroke-width="18"/>'),
    "jogging-track": ("Jogging Track", "#34d399", '<path d="M100 390c80-210 260-260 390-120s240 130 330-90" fill="none" stroke="#fb7185" stroke-width="65"/><path d="M100 390c80-210 260-260 390-120s240 130 330-90" fill="none" stroke="#fff1f2" stroke-width="7" stroke-dasharray="20 20"/><circle cx="230" cy="150" r="40" fill="#fbbf24"/><path d="M0 490h960v110H0z" fill="#a7f3d0"/><path d="M230 500v-70m0 0-30-45m30 45 42-35m-42 35 35 45" stroke="#047857" stroke-width="18" stroke-linecap="round"/>'),
    "yoga-studio": ("Yoga Studio", "#f472b6", '<path d="M130 175Q480 10 830 175v315H130z" fill="#fce7f3"/><path d="M130 175Q480 10 830 175" fill="none" stroke="#db2777" stroke-width="18"/><circle cx="480" cy="220" r="45" fill="#fb7185"/><path d="M480 265v105m0-80-95-45m95 45 95-45m-95 125-80 70m80-70 80 70" stroke="#9d174d" stroke-width="22" stroke-linecap="round"/><path d="M260 470h440" stroke="#db2777" stroke-width="16" stroke-linecap="round"/><path d="M190 450c25-60 55-60 80 0m420 0c25-60 55-60 80 0" fill="none" stroke="#22c55e" stroke-width="12"/>'),
    "cctv-security": ("CCTV Security", "#38bdf8", '<path d="M480 80 760 185v175c0 140-115 230-280 300-165-70-280-160-280-300V185z" fill="#dbeafe" stroke="#2563eb" stroke-width="18"/><path d="M260 255h240l90 65-90 65H260z" fill="#1e40af"/><circle cx="295" cy="320" r="30" fill="#7dd3fc"/><path d="M520 255v130m0-65h110v100" fill="none" stroke="#1e40af" stroke-width="22"/><circle cx="630" cy="420" r="35" fill="#0ea5e9"/><path d="M150 515h120m420 0h120" stroke="#60a5fa" stroke-width="16"/>'),
    "covered-parking": ("Covered Parking", "#60a5fa", '<path d="M100 230h760v300H100z" fill="#dbeafe"/><path d="M70 235 185 100h590l115 135" fill="#2563eb"/><path d="M145 270v260m670-260v260" stroke="#1e3a8a" stroke-width="24"/><path d="M240 380h220v100H240zm270 0h220v100H510z" fill="#475569"/><path d="m300 380 35-55h80l35 55m60 0 35-55h80l35 55" fill="#94a3b8"/><circle cx="290" cy="480" r="20" fill="#0f172a"/><circle cx="410" cy="480" r="20" fill="#0f172a"/><circle cx="560" cy="480" r="20" fill="#0f172a"/><circle cx="680" cy="480" r="20" fill="#0f172a"/>'),
    "truck-parking": ("Truck Parking", "#fb923c", '<path d="M80 390h500V210H80z" fill="#fdba74"/><path d="M580 285h170l130 105v90H580z" fill="#f97316"/><path d="M110 240h440v115H110z" fill="#fff7ed"/><path d="M620 315h100v70H620z" fill="#fed7aa"/><circle cx="230" cy="460" r="55" fill="#334155"/><circle cx="230" cy="460" r="23" fill="#cbd5e1"/><circle cx="660" cy="460" r="55" fill="#334155"/><circle cx="660" cy="460" r="23" fill="#cbd5e1"/>'),
    "loading-dock": ("Loading Dock", "#fbbf24", '<path d="M100 170h620v350H100z" fill="#fef3c7"/><path d="M720 270h150v250H720z" fill="#f59e0b"/><path d="M175 250h220v190H175zm300 0h170v190H475z" fill="#fff" stroke="#d97706" stroke-width="14"/><path d="M700 520h200M80 520h820" stroke="#92400e" stroke-width="20"/><path d="m390 470 70-70 70 70m-70-70v150" fill="none" stroke="#b45309" stroke-width="18"/>'),
    "power-backup": ("Power Backup", "#facc15", '<path d="M480 80 740 175v180c0 125-105 210-260 270-155-60-260-145-260-270V175z" fill="#fef9c3" stroke="#ca8a04" stroke-width="18"/><path d="m515 165-150 190h115l-30 145 160-220H485z" fill="#eab308"/><path d="M190 525h580" stroke="#a16207" stroke-width="16"/>'),
    "co-working-lounge": ("Co-working Lounge", "#2dd4bf", '<path d="M100 160h760v360H100z" fill="#ccfbf1"/><path d="M160 400h290v30H160zm350 0h290v30H510z" fill="#0f766e"/><path d="M190 290h230v100H190zm350 0h230v100H540z" fill="#fff" stroke="#14b8a6" stroke-width="12"/><path d="M290 430v80m150-80v80m180-80v80m150-80v80" stroke="#115e59" stroke-width="16"/><circle cx="300" cy="235" r="28" fill="#fbbf24"/><circle cx="660" cy="235" r="28" fill="#fbbf24"/>'),
    "conference-hall": ("Conference Hall", "#818cf8", '<path d="M100 150h760v380H100z" fill="#e0e7ff"/><rect x="220" y="220" width="520" height="170" rx="18" fill="#fff" stroke="#6366f1" stroke-width="16"/><path d="M480 390v120m-280 0h560" stroke="#4338ca" stroke-width="18"/><path d="M290 460v60m120-60v60m140-60v60m120-60v60" stroke="#818cf8" stroke-width="24" stroke-linecap="round"/><circle cx="480" cy="305" r="32" fill="#a5b4fc"/>'),
    "swimming-pool": ("Swimming Pool", "#22d3ee", '<path d="M130 245h700l-60 270H190z" fill="#67e8f9" stroke="#0891b2" stroke-width="18"/><path d="M155 320q55-40 110 0t110 0 110 0 110 0 110 0 110 0" fill="none" stroke="#ecfeff" stroke-width="16"/><path d="M210 180v80m75-80v80m75-80v80" stroke="#0284c7" stroke-width="14"/><circle cx="735" cy="155" r="48" fill="#fde047"/><path d="M130 540h700" stroke="#0e7490" stroke-width="14"/>'),
}

for category, (title, accent, scene) in CATEGORIES.items():
    folder = ROOT / category
    folder.mkdir(parents=True, exist_ok=True)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 600" role="img" aria-labelledby="title desc">
<title id="title">Illustrative {escape(title)} amenity reference</title>
<desc id="desc">Original vector illustration, not a photograph of any specific property. {escape(DISCLAIMER)}</desc>
<defs><linearGradient id="bg" x2="0" y2="1"><stop stop-color="#f8fafc"/><stop offset="1" stop-color="{accent}" stop-opacity=".20"/></linearGradient></defs>
<rect width="960" height="600" rx="30" fill="url(#bg)"/>{scene}
<rect x="22" y="22" width="916" height="556" rx="24" fill="none" stroke="{accent}" stroke-opacity=".55" stroke-width="4"/>
<text x="480" y="565" text-anchor="middle" font-family="Arial,sans-serif" font-size="25" font-weight="700" fill="#0f172a">ILLUSTRATIVE AMENITY REFERENCE · {escape(title.upper())}</text></svg>'''
    (folder / f"{category}.svg").write_text(svg, encoding="utf-8")

(ROOT / "ASSET_MANIFEST.md").write_text(
    "# Local illustrative amenity assets\n\n"
    "All SVGs in this directory are original developer-authored vector illustrations. "
    "They are not photographs and do not depict a particular property. Reuse only when "
    "the catalog lists that amenity. Display disclaimer: `" + DISCLAIMER + "`\n",
    encoding="utf-8",
)
print(f"Generated {len(CATEGORIES)} original amenity SVGs in {ROOT}")
