import io
import re
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin
from sqlalchemy import select

from app.core.config import settings
from app.models import Attachment
from app.services import attachment_service as files


@pytest.fixture(autouse=True)
def upload_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "upload_max_bytes", 5_000_000)
    monkeypatch.setattr(settings, "upload_max_pixels", 16_000_000)
    monkeypatch.setattr(settings, "upload_max_dimension", 2560)
    monkeypatch.setattr(settings, "upload_max_per_ticket", 5)
    monkeypatch.setattr(settings, "upload_max_total_bytes", 500_000_000)
    monkeypatch.setattr(settings, "upload_rate_limit_per_minute", 100)


def image_bytes(image_format="PNG", size=(40, 30), color="red", mode="RGB", **save):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, image_format, **save)
    return buffer.getvalue()


def noise_png() -> bytes:
    """An image that does not compress well, so cutting it in half really breaks it."""
    buffer = io.BytesIO()
    Image.effect_noise((100, 100), 60).convert("RGB").save(buffer, "PNG")
    return buffer.getvalue()


def stored_files():
    folder = Path(settings.upload_dir)
    return sorted(folder.glob("*")) if folder.exists() else []


# --- cleaning an image ---------------------------------------------------------------


def test_a_png_is_accepted_and_measured():
    result = files.clean_image(image_bytes("PNG", size=(40, 30)))
    assert (result.content_type, result.extension) == ("image/png", ".png")
    assert (result.width, result.height) == (40, 30)


@pytest.mark.parametrize(
    ("image_format", "content_type", "extension"),
    [("JPEG", "image/jpeg", ".jpg"), ("WEBP", "image/webp", ".webp")],
)
def test_jpeg_and_webp_are_accepted(image_format, content_type, extension):
    result = files.clean_image(image_bytes(image_format))
    assert (result.content_type, result.extension) == (content_type, extension)


def test_exif_data_is_removed_and_the_orientation_is_applied():
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"  # the camera make
    exif[0x0112] = 6  # "rotate 90 degrees"
    original = image_bytes("JPEG", size=(40, 20), exif=exif.tobytes())
    assert b"SecretCamera" in original  # the sample really did contain it
    result = files.clean_image(original)
    assert (result.width, result.height) == (20, 40)
    assert b"SecretCamera" not in result.data
    with Image.open(io.BytesIO(result.data)) as out:
        assert not out.getexif()


def test_png_text_chunks_are_removed():
    info = PngImagePlugin.PngInfo()
    info.add_text("Author", "SecretPerson")
    original = image_bytes("PNG", pnginfo=info)
    assert b"SecretPerson" in original
    assert b"SecretPerson" not in files.clean_image(original).data


def test_palette_images_are_converted():
    result = files.clean_image(image_bytes("PNG", mode="P", color=0))
    with Image.open(io.BytesIO(result.data)) as out:
        assert out.mode in ("RGB", "RGBA")


def test_large_images_are_scaled_down(monkeypatch):
    monkeypatch.setattr(settings, "upload_max_dimension", 50)
    result = files.clean_image(image_bytes("PNG", size=(100, 40)))
    assert (result.width, result.height) == (50, 20)


def test_images_with_too_many_pixels_are_refused(monkeypatch):
    monkeypatch.setattr(settings, "upload_max_pixels", 1000)
    with pytest.raises(files.UploadRejected) as error:
        files.clean_image(image_bytes("PNG", size=(40, 30)))  # 1200 pixels
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"", 422),
        (b"not an image at all", 422),
        (b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", 422),
        (image_bytes("GIF"), 415),
        (image_bytes("BMP"), 415),
        (noise_png()[:5000], 422),  # cut off in the middle
    ],
)
def test_other_files_are_refused(data, status):
    with pytest.raises(files.UploadRejected) as error:
        files.clean_image(data)
    assert error.value.status_code == status


@pytest.mark.parametrize(
    ("original", "extension", "expected"),
    [
        ("../../etc/passwd", ".png", "passwd.png"),
        ("C:\\fakepath\\shot.png", ".png", "shot.png"),
        ("my shot.JPEG", ".jpg", "my shot.jpg"),
        ("", ".png", "screenshot.png"),
        (None, ".webp", "screenshot.webp"),
        ('<script>"x".png', ".png", "scriptx.png"),
        ("a" * 300 + ".png", ".png", "a" * 60 + ".png"),
    ],
)
def test_display_names_are_made_safe(original, extension, expected):
    assert files.safe_display_name(original, extension) == expected


def test_stored_names_cannot_escape_the_folder():
    for bad in ("../x.png", "x.png", "a" * 32 + ".exe", "a" * 32 + ".png/../x"):
        with pytest.raises(ValueError):
            files.file_path(bad)
    assert files.file_path("a" * 32 + ".png").parent == Path(settings.upload_dir)


# --- through the API -------------------------------------------------------------------


@pytest.fixture()
def people(make_user, auth_headers):
    make_user("user@example.com", name="Alex Example")
    make_user("other@example.com")
    make_user("agent@example.com", role="agent", name="Sam Agent")
    return {
        "user": auth_headers("user@example.com"),
        "other": auth_headers("other@example.com"),
        "agent": auth_headers("agent@example.com"),
    }


def new_ticket(client, headers):
    response = client.post(
        "/tickets", json={"title": "Error dialog", "description": "See screenshot"}, headers=headers
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def upload(client, headers, ticket_id, data, name="shot.png", content_type="image/png"):
    return client.post(
        f"/tickets/{ticket_id}/attachments",
        files={"file": (name, data, content_type)},
        headers=headers,
    )


def test_upload_stores_a_clean_copy_under_a_random_name(client, db, people):
    tid = new_ticket(client, people["user"])
    response = upload(client, people["user"], tid, image_bytes("PNG"), name="Screen Shot.png")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["filename"] == "Screen Shot.png"
    assert body["content_type"] == "image/png"
    assert (body["width"], body["height"]) == (40, 30)
    assert body["uploader"]["name"] == "Alex Example"
    db.expire_all()
    row = db.scalar(select(Attachment))
    assert re.fullmatch(r"[0-9a-f]{32}\.png", row.stored_name)
    [path] = stored_files()
    assert path.name == row.stored_name
    assert path.stat().st_size == row.size_bytes == body["size_bytes"]


def test_the_claimed_type_and_name_are_ignored(client, people):
    tid = new_ticket(client, people["user"])
    response = upload(
        client,
        people["user"],
        tid,
        image_bytes("JPEG"),
        name="x.exe",
        content_type="application/x-msdownload",
    )
    assert response.status_code == 201
    assert response.json()["filename"] == "x.jpg"
    assert response.json()["content_type"] == "image/jpeg"


@pytest.mark.parametrize(
    ("data", "status"),
    [
        (b"MZ this is a program, not a picture", 422),
        (b"", 422),
        (image_bytes("GIF"), 415),
    ],
)
def test_disguised_files_are_rejected_and_nothing_is_stored(client, db, people, data, status):
    tid = new_ticket(client, people["user"])
    assert upload(client, people["user"], tid, data).status_code == status
    db.expire_all()
    assert db.scalar(select(Attachment)) is None
    assert stored_files() == []


def test_files_over_the_size_limit_are_refused(client, people, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_bytes", 1000)
    tid = new_ticket(client, people["user"])
    assert upload(client, people["user"], tid, noise_png()).status_code == 413
    assert stored_files() == []


def test_a_ticket_can_only_hold_so_many_images(client, people, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_per_ticket", 2)
    tid = new_ticket(client, people["user"])
    codes = [upload(client, people["user"], tid, image_bytes("PNG")).status_code for _ in range(3)]
    assert codes == [201, 201, 409]
    assert len(stored_files()) == 2


def test_the_storage_quota_is_enforced(client, people, monkeypatch):
    monkeypatch.setattr(settings, "upload_max_total_bytes", 1)
    tid = new_ticket(client, people["user"])
    assert upload(client, people["user"], tid, image_bytes("PNG")).status_code == 507
    assert stored_files() == []


def test_uploads_are_rate_limited(client, people, monkeypatch):
    monkeypatch.setattr(settings, "upload_rate_limit_per_minute", 2)
    tid = new_ticket(client, people["user"])
    codes = [upload(client, people["user"], tid, image_bytes("PNG")).status_code for _ in range(3)]
    assert codes == [201, 201, 429]


def test_who_can_upload(client, people):
    tid = new_ticket(client, people["user"])
    assert upload(client, {}, tid, image_bytes("PNG")).status_code == 401
    assert upload(client, people["other"], tid, image_bytes("PNG")).status_code == 404
    assert upload(client, people["agent"], tid, image_bytes("PNG")).status_code == 201
    assert upload(client, people["user"], 99999, image_bytes("PNG")).status_code == 404


def test_requesters_cannot_add_to_closed_tickets_but_staff_can(client, people):
    tid = new_ticket(client, people["user"])
    client.patch(
        f"/tickets/{tid}",
        json={"status": "closed", "resolution_code": "solution_provided"},
        headers=people["agent"],
    )
    assert upload(client, people["user"], tid, image_bytes("PNG")).status_code == 409
    assert upload(client, people["agent"], tid, image_bytes("PNG")).status_code == 201


def test_download_returns_the_stored_image_with_safe_headers(client, people):
    tid = new_ticket(client, people["user"])
    created = upload(client, people["user"], tid, image_bytes("PNG"), name="Screen Shot.png").json()
    url = f"/tickets/{tid}/attachments/{created['id']}"
    response = client.get(url, headers=people["user"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]
    assert response.headers["content-disposition"].startswith("inline")
    assert len(response.content) == created["size_bytes"]
    with Image.open(io.BytesIO(response.content)) as shown:
        assert shown.size == (40, 30)
    assert (
        client.get(url + "?download=true", headers=people["agent"])
        .headers["content-disposition"]
        .startswith("attachment")
    )


def test_download_permissions_and_wrong_ids(client, people):
    first = new_ticket(client, people["user"])
    second = new_ticket(client, people["user"])
    created = upload(client, people["user"], first, image_bytes("PNG")).json()
    url = f"/tickets/{first}/attachments/{created['id']}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=people["other"]).status_code == 404
    # an image id from another ticket does not work through this ticket's address
    assert (
        client.get(
            f"/tickets/{second}/attachments/{created['id']}", headers=people["user"]
        ).status_code
        == 404
    )
    assert (
        client.get(f"/tickets/{first}/attachments/99999", headers=people["user"]).status_code == 404
    )


def test_a_missing_file_is_a_404_not_a_crash(client, people):
    tid = new_ticket(client, people["user"])
    created = upload(client, people["user"], tid, image_bytes("PNG")).json()
    for path in stored_files():
        path.unlink()
    assert (
        client.get(
            f"/tickets/{tid}/attachments/{created['id']}", headers=people["user"]
        ).status_code
        == 404
    )


def test_ticket_details_list_the_images(client, people):
    tid = new_ticket(client, people["user"])
    upload(client, people["user"], tid, image_bytes("PNG"), name="first.png")
    upload(client, people["agent"], tid, image_bytes("JPEG"), name="second.jpg")
    for who in ("user", "agent"):
        listed = client.get(f"/tickets/{tid}", headers=people[who]).json()["attachments"]
        assert [(a["filename"], a["uploader"]["name"]) for a in listed] == [
            ("first.png", "Alex Example"),
            ("second.jpg", "Sam Agent"),
        ]


def test_who_can_remove_an_image(client, db, people):
    tid = new_ticket(client, people["user"])
    own = upload(client, people["user"], tid, image_bytes("PNG")).json()
    by_staff = upload(client, people["agent"], tid, image_bytes("PNG")).json()
    base = f"/tickets/{tid}/attachments"
    assert client.delete(f"{base}/{own['id']}").status_code == 401
    assert client.delete(f"{base}/{own['id']}", headers=people["other"]).status_code == 404
    # the requester may not remove an image that staff added
    assert client.delete(f"{base}/{by_staff['id']}", headers=people["user"]).status_code == 403
    assert client.delete(f"{base}/{own['id']}", headers=people["user"]).status_code == 200
    assert len(stored_files()) == 1  # the file is gone from disk too
    assert client.delete(f"{base}/{by_staff['id']}", headers=people["agent"]).status_code == 200
    assert stored_files() == []
    assert client.delete(f"{base}/{own['id']}", headers=people["agent"]).status_code == 404
    db.expire_all()
    assert db.scalar(select(Attachment)) is None


def test_requesters_cannot_remove_images_once_the_ticket_is_closed(client, people):
    tid = new_ticket(client, people["user"])
    own = upload(client, people["user"], tid, image_bytes("PNG")).json()
    client.patch(
        f"/tickets/{tid}",
        json={"status": "closed", "resolution_code": "solution_provided"},
        headers=people["agent"],
    )
    assert (
        client.delete(f"/tickets/{tid}/attachments/{own['id']}", headers=people["user"]).status_code
        == 409
    )


# --- the server's own guards ------------------------------------------------------------------


def test_uploads_must_declare_their_size(client, people):
    tid = new_ticket(client, people["user"])

    def body():
        yield b"x" * 10  # a generator makes the client use chunked transfer encoding

    response = client.post(
        f"/tickets/{tid}/attachments",
        content=body(),
        headers={**people["user"], "Content-Type": "multipart/form-data; boundary=x"},
    )
    assert response.status_code == 411


def test_absurdly_large_requests_are_stopped_early(client, people):
    tid = new_ticket(client, people["user"])
    response = client.post(
        f"/tickets/{tid}/attachments",
        content=b"x",
        headers={
            **people["user"],
            "Content-Type": "multipart/form-data; boundary=x",
            "Content-Length": "99999999",
        },
    )
    assert response.status_code == 413
