"""Photos on the public site: files, alt text, crop focus and credits.

Every photo comes from Unsplash and is used under the Unsplash License
(https://unsplash.com/license): free to use, no permission or attribution needed.
We credit the photographers anyway, on the /credits/ page and in docs/CREDITS.md.

Files live in static/img/photos/ as ``<key>-<width>.webp``. The names are lowercase:
Vercel's file system is case-sensitive even when Windows is not.
"""

from dataclasses import dataclass

LICENSE_URL = "https://unsplash.com/license"


@dataclass(frozen=True)
class Photo:
    key: str
    alt: str
    sizes: tuple[tuple[int, int], ...]  # (width, height) of each file, smallest first
    photographer: str
    unsplash_slug: str
    focus: str = "50% 50%"  # object-position when a frame crops the photo

    @property
    def width(self) -> int:
        return self.sizes[-1][0]

    @property
    def height(self) -> int:
        return self.sizes[-1][1]

    @property
    def source_url(self) -> str:
        return f"https://unsplash.com/photos/{self.unsplash_slug}"

    def path(self, width: int) -> str:
        return f"img/photos/{self.key}-{width}.webp"


_PHOTOS = [
    Photo(
        "hero",
        "A dentist chatting with a smiling patient in a bright treatment room",
        ((800, 600), (1600, 1200)),
        "Harold Hisona",
        "dentist-talking-to-patient-in-a-modern-dental-office-Bg81yWKZlMg",
        focus="42% 50%",
    ),
    Photo(
        "smile",
        "Close-up of a bright, healthy smile",
        ((800, 533), (1600, 1067)),
        "Kamal Hoseinianzade",
        "a-close-up-of-a-womans-mouth-with-white-teeth-RCQnbyQsnUg",
    ),
    Photo(
        "care",
        "A dentist laughing with a patient in a treatment room with a green wall",
        ((700, 1050), (1300, 1950)),
        "Ozkan Guner",
        "a-woman-standing-next-to-a-person-in-a-hospital-bed-tU51A2WWwxw",
        focus="55% 40%",
    ),
    Photo(
        "tech",
        "A gloved hand pointing at a 3D dental scan on a tablet",
        ((700, 467), (1300, 867)),
        "Quang Tri NGUYEN",
        "dentist-pointing-at-dental-scan-VckdJzo7ig0",
        focus="60% 45%",
    ),
    Photo(
        "cat-preventive",
        "A smiling patient in the dental chair during a check-up",
        ((600, 900), (1200, 1800)),
        "Laurent Yasiel",
        "a-woman-is-smiling-while-holding-a-toothbrush-47fKvu4niMk",
        focus="50% 45%",
    ),
    Photo(
        "cat-restorative",
        "A model of a dental implant between two natural teeth",
        ((600, 400), (1200, 800)),
        "Jonathan Borba",
        "dental-implant-model-with-teeth-W9YEY6G8LVM",
        focus="50% 55%",
    ),
    Photo(
        "cat-cosmetic",
        "A woman with curly hair laughing, showing a bright smile",
        ((600, 400), (1200, 800)),
        "Lesly Juarez",
        "long-black-haired-woman-smiling-close-up-photography-1AhGNGKuhR0",
        focus="60% 35%",
    ),
    Photo(
        "cat-orthodontics",
        "Hands holding clear aligners and their case",
        ((600, 429), (1200, 857)),
        "Candid",
        "hands-holding-dental-aligners-and-whitener-WFsNCIn8OF4",
        focus="55% 40%",
    ),
    Photo(
        "cat-surgery",
        "A dentist studying a set of dental X-rays",
        ((600, 400), (1200, 800)),
        "Jonathan Borba",
        "dentist-examining-dental-x-ray-scans-v_2FRXEba94",
        focus="40% 45%",
    ),
    Photo(
        "cat-pediatric",
        "A smiling boy sitting in a dental chair",
        ((600, 750), (1200, 1500)),
        "Nate Johnston",
        "man-in-blue-denim-jacket-sitting-on-chair-UhVxAkKw8gQ",
        focus="50% 40%",
    ),
    Photo(
        "cat-emergency",
        "A dentist treating a patient in the chair",
        ((600, 900), (1200, 1800)),
        "Ozkan Guner",
        "a-dentist-working-on-a-patient-AWqHc49SU-c",
        focus="50% 35%",
    ),
    Photo(
        "studio-1",
        "A bright treatment room with a dental chair, cabinets and large windows",
        ((600, 401), (1400, 936)),
        "Benyamin Bohlouli",
        "modern-dental-office-with-chair-and-equipment-e7MJLM5VGjY",
    ),
    Photo(
        "studio-2",
        "A blue dental chair beside a colorful painting",
        ((600, 400), (1400, 933)),
        "Ozkan Guner",
        "a-dentist-chair-in-a-room-with-a-painting-on-the-wall-aFqSRokmw2E",
    ),
    Photo(
        "studio-3",
        "A white dental chair in a calm room with a window",
        ((600, 900), (1400, 2100)),
        "Katarzyna Zygnerska",
        "a-white-dental-chair-in-a-room-with-a-window-44jaETSVX2I",
    ),
    Photo(
        "studio-4",
        "A dentist pointing at an X-ray on a screen while talking with a young patient",
        ((600, 450), (1400, 1050)),
        "Caroline LM",
        "man-in-white-dress-shirt-holding-black-pen--m-4tYmtLlI",
    ),
    Photo(
        "studio-5",
        "A treatment room with an orange dental chair",
        ((600, 400), (1400, 933)),
        "Atikah Akhtar",
        "dental-chair-in-clinical-office-XJptUS8nbhs",
    ),
]

PHOTOS = {photo.key: photo for photo in _PHOTOS}

# The "Inside the studio" gallery on the home page.
STUDIO = [
    ("studio-1", "Bright rooms with plenty of daylight"),
    ("studio-2", "Art on the walls instead of tooth posters"),
    ("studio-4", "Scans on screen, explained step by step"),
    ("studio-3", "Quiet, uncluttered treatment rooms"),
    ("studio-5", "A splash of color for younger patients"),
]

# One photo and a one-line introduction per treatment category.
CATEGORY_PHOTOS = {
    "preventive": ("cat-preventive", "Check-ups, cleans and gum care that keep small problems small."),
    "restorative": ("cat-restorative", "Fillings, crowns and root canals that repair teeth and keep them for life."),
    "cosmetic": ("cat-cosmetic", "Whitening and veneers, planned with a digital preview before anything starts."),
    "orthodontics": ("cat-orthodontics", "Clear aligners and braces for straighter teeth at any age."),
    "surgery": ("cat-surgery", "Wisdom teeth and implant planning, with 3D imaging and sedation options."),
    "pediatric": ("cat-pediatric", "Short, playful visits that help children enjoy coming to the dentist."),
    "emergency": ("cat-emergency", "Same-day care for toothache, swelling and broken teeth."),
}
