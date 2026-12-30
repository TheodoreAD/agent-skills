"""`screenshots` from an itch.io or GOG game page, on fakes."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "research-library" / "scripts" / "library.py"
spec = importlib.util.spec_from_file_location("library_store_shots_script", SCRIPT)
assert spec is not None
assert spec.loader is not None
library = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = library
spec.loader.exec_module(library)


ITCH = '<div class="screenshot_list"><a data-image_lightbox="true" href="https://img.itch.zone/x/original/a.png">'
GOG = (
    '<img class="mobile-slider__image" src="https://images.gog-statics.com/0a1b_product_card_v2_mobile_slider_639.jpg">'
    '<img class="other" src="https://images.gog-statics.com/ffff_product_card_v2_thumbnail_180.jpg">'
)


@pytest.mark.parametrize(
    ("url", "html", "entry_name", "shot"),
    [
        ("https://dev.itch.io/hike", ITCH, "dev.itch.io--hike", "https://img.itch.zone/x/original/a.png"),
        ("https://www.gog.com/en/game/valley", GOG, "www.gog.com--valley", "https://images.gog-statics.com/0a1b.jpg"),
    ],
    ids=["itch", "gog"],
)
def test_screenshots_of_an_itch_or_gog_page(tmp_path, url, html, entry_name, shot):
    (tmp_path / "research").mkdir()
    asked: list[str] = []

    def page(address):
        return library.Fetched(address, 200, html.encode(), "text/html; charset=utf-8")

    def picture(address):
        asked.append(address)
        return b"png"

    args = library.build_parser().parse_args(["screenshots", url, "--root", str(tmp_path / "research")])
    payload = library.cmd_screenshots(args, library.LiveRunner(), fetch=page, fetch_bytes=picture)
    assert payload["name"] == entry_name
    assert asked[0] == shot
    assert "study only" in (Path(payload["path"]) / "SOURCE.md").read_text(encoding="utf-8")
