import io
import json

import pytest

from scripts.open_dashboard import DEFAULT_URL, open_dashboard, read_credentials, validate_url


def test_dashboard_url_rejects_embedded_credentials_and_queries():
    assert validate_url(DEFAULT_URL) == DEFAULT_URL
    assert validate_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"
    for url in (
        "https://example.com/?key=secret",
        "https://user:password@example.com",
        "http://example.com",
    ):
        with pytest.raises(ValueError):
            validate_url(url)


def test_credentials_only_include_browser_roles():
    assert read_credentials(io.StringIO(json.dumps({"operator": "o", "approver": "a"}))) == {
        "operator": "o",
        "approver": "a",
    }
    with pytest.raises(ValueError):
        read_credentials(
            io.StringIO(json.dumps({"operator": "o", "approver": "a", "workflow": "w"}))
        )
    with pytest.raises(ValueError):
        read_credentials(io.StringIO(json.dumps({"operator": "", "approver": "a"})))


def test_browser_fills_in_memory_and_loads_scenarios():
    from unittest.mock import Mock

    browser = Mock()
    page = browser.new_page.return_value
    result = open_dashboard(DEFAULT_URL, {"operator": "o", "approver": "a"}, browser)
    assert result is page
    page.goto.assert_called_once_with(DEFAULT_URL, wait_until="domcontentloaded", timeout=30000)
    calls = [call.args[0] for call in page.locator.call_args_list]
    assert calls == [
        "details.credentials summary",
        "#operator-key",
        "#approver-key",
        "#connect",
        "#start:not([disabled])",
        ".scenario",
        "details.credentials summary",
    ]
    page.wait_for_function.assert_not_called()
    page.locator("#start:not([disabled])").wait_for.assert_called_once_with(
        state="visible", timeout=30000
    )
