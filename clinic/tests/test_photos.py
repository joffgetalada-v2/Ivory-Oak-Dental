import os
from pathlib import Path

from django.conf import settings
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from clinic.models import Service
from clinic.photos import CATEGORY_PHOTOS, LICENSE_URL, PHOTOS, STUDIO

PHOTO_DIR = Path(settings.BASE_DIR) / "static" / "img" / "photos"


def render(snippet: str) -> str:
    return Template("{% load clinic_tags %}" + snippet).render(Context())


class PhotoRegistryTests(SimpleTestCase):
    def setUp(self):
        # os.listdir keeps each name's exact case, even on Windows.
        self.on_disk = set(os.listdir(PHOTO_DIR))
        self.expected = {Path(photo.path(width)).name for photo in PHOTOS.values() for width, _ in photo.sizes}

    def test_every_size_has_a_file_with_the_exact_name(self):
        """Vercel runs on Linux, where a file name that differs only in case is missing."""
        self.assertEqual(self.expected - self.on_disk, set())

    def test_no_unused_photo_files(self):
        self.assertEqual(self.on_disk - self.expected, set())

    def test_categories_and_studio_use_registered_photos(self):
        self.assertEqual(set(CATEGORY_PHOTOS), set(Service.Category.values))
        for key in [key for key, _ in CATEGORY_PHOTOS.values()] + [key for key, _ in STUDIO]:
            with self.subTest(photo=key):
                self.assertIn(key, PHOTOS)

    def test_every_photo_has_alt_text_and_a_credit(self):
        for photo in PHOTOS.values():
            with self.subTest(photo=photo.key):
                self.assertTrue(photo.alt)
                self.assertTrue(photo.photographer)
                self.assertTrue(photo.source_url.startswith("https://unsplash.com/photos/"))

    def test_service_photo_follows_its_category(self):
        service = Service(name="Veneers", category=Service.Category.COSMETIC)
        self.assertEqual(service.photo_key, "cat-cosmetic")


class PhotoTagTests(SimpleTestCase):
    def test_renders_a_responsive_lazy_image(self):
        html = render("{% photo 'hero' sizes='50vw' css_class='hero-img' %}")
        hero = PHOTOS["hero"]
        self.assertIn('class="photo hero-img"', html)
        self.assertIn(f'srcset="/static/img/photos/hero-800.webp 800w, /static/img/photos/hero-1600.webp 1600w"', html)
        self.assertIn('sizes="50vw"', html)
        self.assertIn(f'width="{hero.width}" height="{hero.height}"', html)
        self.assertIn(f'alt="{hero.alt}"', html)
        self.assertIn('loading="lazy"', html)

    def test_priority_photo_loads_straight_away(self):
        html = render("{% photo 'hero' priority=True %}")
        self.assertIn('loading="eager" fetchpriority="high"', html)
        self.assertNotIn('loading="lazy"', html)

    def test_decorative_photo_has_empty_alt(self):
        self.assertIn('alt=""', render("{% photo 'studio-1' alt='' %}"))

    def test_photo_url_picks_the_largest_file_by_default(self):
        self.assertEqual(render("{% photo_url 'smile' %}"), "/static/img/photos/smile-1600.webp")
        self.assertEqual(render("{% photo_url 'smile' 800 %}"), "/static/img/photos/smile-800.webp")


class CreditsPageTests(TestCase):
    def test_lists_every_photo_with_a_link_to_the_original(self):
        response = self.client.get(reverse("clinic:credits"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, LICENSE_URL)
        for photo in PHOTOS.values():
            with self.subTest(photo=photo.key):
                self.assertContains(response, photo.source_url)

    def test_footer_links_to_the_credits(self):
        response = self.client.get(reverse("clinic:home"))
        self.assertContains(response, f'href="{reverse("clinic:credits")}"')
