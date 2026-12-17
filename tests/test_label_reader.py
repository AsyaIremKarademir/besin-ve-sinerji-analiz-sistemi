from __future__ import annotations

import json
from io import BytesIO

import pytest
from google.genai import errors, types
from PIL import Image

from besin_sinerji.assistant.label_explainer import MAX_ATTEMPTS, ExplainerError, LimitReachedError, prepare_terms
from besin_sinerji.assistant.label_reader import MAX_PHOTO_BYTES, MAX_SIDE, LabelReader, PhotoError, prepare_photo
from besin_sinerji.config import load_settings


def _photo(size=(800, 600), kind="JPEG", mode="RGB", exif=None):
    output = BytesIO()
    extra = {"exif": exif} if exif else {}
    Image.new(mode, size, "white").save(output, kind, **extra)
    return output.getvalue()


class FakeClient:
    def __init__(self, *responses):
        self.models = self
        self.responses = list(responses)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append((model, contents))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _answer(text, found=True):
    return _raw(json.dumps({"bulundu": found, "metin": text}, ensure_ascii=False))


def _raw(text):
    content = types.Content(role="model", parts=[types.Part(text=text)])
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


def _read(client, photo=None, reserve=lambda: True):
    return LabelReader(client, ("a", "b")).read(photo or _photo(), reserve)


def test_photo_text_is_returned_unchanged():
    client = FakeClient(_answer("Şeker, süttozu (%12).\nFındık içerebilir. "))

    assert _read(client) == "Şeker, süttozu (%12).\nFındık içerebilir."
    part = client.calls[0][1][0].parts[0]
    assert part.inline_data.mime_type == "image/jpeg"


def test_photo_is_shrunk_and_location_is_removed():
    exif = Image.Exif()
    exif[0x010E] = "gizli"
    exif[0x8825] = {1: "N", 2: (41.0, 0.0, 0.0)}
    with Image.open(BytesIO(prepare_photo(_photo((5000, 3000), exif=exif)))) as image:
        assert max(image.size) == MAX_SIDE
        assert not image.getexif()


def test_rotated_phone_photo_is_turned_upright():
    exif = Image.Exif()
    exif[0x0112] = 6
    with Image.open(BytesIO(prepare_photo(_photo((800, 400), exif=exif)))) as image:
        assert image.size == (600, 1200)


def test_transparent_png_becomes_white():
    output = BytesIO()
    Image.new("RGBA", (400, 400), (0, 0, 0, 0)).save(output, "PNG")
    with Image.open(BytesIO(prepare_photo(output.getvalue()))) as image:
        assert min(image.getpixel((200, 200))) > 250


@pytest.mark.parametrize(
    "photo", [b"", b"bu bir resim degil", _photo((10, 10)), _photo(kind="GIF"), _photo()[:200], b"x" * (MAX_PHOTO_BYTES + 1)]
)
def test_bad_photo_uses_no_request(photo):
    used = []
    client = FakeClient()
    with pytest.raises(PhotoError):
        LabelReader(client, ("a",)).read(photo, lambda: used.append(1) or True)
    assert not used and not client.calls


@pytest.mark.parametrize("answer", [_answer("", False), _answer("Şeker", False), _answer("  "), _answer("[okunamadı], [okunamadı]")])
def test_photo_without_a_list_is_an_error(answer):
    with pytest.raises(PhotoError):
        _read(FakeClient(answer))


@pytest.mark.parametrize("text", ["bozuk", "[]", "{}", '{"bulundu": true, "metin": 5}'])
def test_broken_answer_is_an_error(text):
    with pytest.raises(ExplainerError):
        _read(FakeClient(_raw(text)))


def test_attempts_and_daily_limit_are_respected():
    busy = errors.APIError(503, {"error": {"message": "x", "status": "X"}})
    client = FakeClient(*[busy] * 5)
    with pytest.raises(ExplainerError):
        _read(client)
    assert len(client.calls) == MAX_ATTEMPTS

    client = FakeClient()
    with pytest.raises(LimitReachedError):
        _read(client, reserve=lambda: False)
    assert client.calls == []


def test_unreadable_mark_is_never_asked_again():
    assert prepare_terms(["okunamadı", "[okunamadı]", "zorbalin"]) == ["zorbalin"]


def test_no_key_means_no_reader(clean_env):
    assert LabelReader.from_settings(load_settings(clean_env)) is None


@pytest.mark.parametrize("size", [(900, 60), (700, 150), (400, 120), (300, 25), (150, 190), (100, 100)])
def test_cropped_label_is_accepted_and_enlarged(size):
    assert _read(FakeClient(_answer("Şeker, tuz")), _photo(size)) == "Şeker, tuz"
    with Image.open(BytesIO(prepare_photo(_photo(size)))) as image:
        assert max(image.size) == min(1200, max(size) * 3)
