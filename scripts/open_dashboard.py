"""Open the sample in an isolated Edge profile without placing keys in URLs or storage."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_URL = "https://memberflow-api.redbeach-c25b20f5.eastus2.azurecontainerapps.io"


def validate_url(value):
    parsed = urlsplit(value)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(
            "Dashboard URL must not contain credentials, query parameters or fragments"
        )
    if parsed.scheme == "https" and parsed.hostname:
        return value
    if parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"}:
        return value
    raise ValueError("Use HTTPS, or loopback HTTP for a local sample")


def edge_path():
    paths = [
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "Microsoft"
        / "Edge"
        / "Application"
        / "msedge.exe",
    ]
    for path in paths:
        if path.is_file():
            return str(path)
    raise FileNotFoundError(
        "Microsoft Edge was not found. Install Edge or use the manual dashboard steps."
    )


def read_credentials(stream):
    data = json.load(stream)
    if not isinstance(data, dict) or set(data) != {"operator", "approver"}:
        raise ValueError("Expected only operator and approver keys on standard input")
    if not all(isinstance(value, str) and value for value in data.values()):
        raise ValueError("Both sample keys must be nonempty")
    return data


def open_dashboard(url, credentials, browser):
    page = browser.new_page()
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    page.locator("details.credentials summary").click()
    page.locator("#operator-key").fill(credentials["operator"])
    page.locator("#approver-key").fill(credentials["approver"])
    page.locator("#connect").click()
    page.locator("#start:not([disabled])").wait_for(state="visible", timeout=30000)
    page.locator(".scenario").first.wait_for(state="visible", timeout=30000)
    page.locator("details.credentials summary").click()
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    args = parser.parse_args()
    try:
        from playwright.sync_api import Error as BrowserError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "Browser launcher dependency missing; use scripts/open-dashboard.ps1 to install it.",
            file=sys.stderr,
        )
        return 1
    try:
        url = validate_url(args.url)
        credentials = read_credentials(sys.stdin)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=edge_path(), headless=False)
            try:
                page = open_dashboard(url, credentials, browser)
                print("Dashboard ready. Close the browser window when finished.", flush=True)
                page.wait_for_event("close", timeout=0)
            finally:
                browser.close()
    except (BrowserError, OSError, ValueError) as exc:
        print(f"Could not open the sample: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
