"""Backend unit tests that do not require HTTP or analysis jobs."""

import pytest

from backend.database.connection import normalize_mysql_url
from backend.services.auth_service import hash_password, verify_password
from backend.services.serializers import media_url
from backend.services.video_service import VideoValidationError, clean_original_filename


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///./urbaneye.db",
        "postgresql://user:pass@localhost/db",
        "mongodb://localhost:27017/urbaneye",
        "",
        "not-a-url",
    ],
)
def test_non_mysql_database_urls_are_rejected(url):
    with pytest.raises(ValueError):
        normalize_mysql_url(url)


def test_mysql_url_is_normalised_to_pymysql():
    assert (
        normalize_mysql_url("mysql://u:p@localhost:3307/db")
        == "mysql+pymysql://u:p@localhost:3307/db"
    )
    assert (
        normalize_mysql_url("mysql+pymysql://u:p@localhost:3307/db")
        == "mysql+pymysql://u:p@localhost:3307/db"
    )


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("StrongPass123!")
    second = hash_password("StrongPass123!")
    assert first != second
    assert first.startswith("$2")
    assert verify_password("StrongPass123!", first)
    assert not verify_password("wrong-password", first)
    assert not verify_password("StrongPass123!", "not-a-hash")


def test_media_url_normalisation():
    assert media_url("uploads/frames/a.jpg") == "/uploads/frames/a.jpg"
    assert media_url("frames/a.jpg") == "/uploads/frames/a.jpg"
    assert media_url("frames\\a.jpg") == "/uploads/frames/a.jpg"
    assert media_url(None) is None


def test_filename_cleaning_strips_paths_and_requires_a_name():
    assert clean_original_filename("C:\\fakepath\\road video.mp4") == "road video.mp4"
    assert clean_original_filename("../../etc/passwd") == "passwd"
    with pytest.raises(VideoValidationError):
        clean_original_filename("   ")
    with pytest.raises(VideoValidationError):
        clean_original_filename(None)
