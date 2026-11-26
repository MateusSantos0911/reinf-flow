import pytest

from reinf_service.config import settings


@pytest.fixture(autouse=True)
def keep_existing_api_tests_in_local_mode():
    """Authentication is enabled explicitly only by security-specific tests."""
    object.__setattr__(settings, "auth_enabled", False)
    yield
    object.__setattr__(settings, "auth_enabled", False)

