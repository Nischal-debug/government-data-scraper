"""A small, reusable HTTP client built on the requests library.

It only retrieves a URL and reports what happened. It does not parse,
save or follow links found inside the page.
"""

import time
from datetime import datetime, timezone

import requests

# Seconds to wait: (to connect, for the server to send data).
# Without a timeout, a request can hang forever.
DEFAULT_TIMEOUT = (10, 30)

# Identifies our program to the websites we visit.
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "text/html,application/xhtml+xml",
}

MAX_ATTEMPTS = 3  # the first try plus 2 retries
RETRY_DELAY_SECONDS = 1  # waits 1 second, then 2 seconds
RETRY_STATUS_CODES = {500, 502, 503, 504}


def _attempt(url, timeout):
    """Make one request. Return (result, whether a retry is worthwhile)."""
    # Start with every key present, so callers always get the same shape.
    result = {
        "requested_url": url,
        "final_url": None,
        "status_code": None,
        "content_type": None,
        "text": None,
        "retrieved_at": None,  # UTC time when the attempts finished
        "success": False,
        "error": None,
    }
    retry = False

    try:
        # Redirects are followed automatically for GET requests.
        response = requests.get(url, headers=DEFAULT_HEADERS, timeout=timeout)

        # Record the response details before checking the status,
        # so they are kept even for errors such as 404 or 500.
        result["final_url"] = response.url
        result["status_code"] = response.status_code
        result["content_type"] = response.headers.get("Content-Type")

        # If the server does not name a character set, requests may guess
        # poorly and garble Nepali text. Detect it from the content instead.
        if "charset" not in (result["content_type"] or "").lower():
            response.encoding = response.apparent_encoding

        result["text"] = response.text

        # Raises HTTPError for 4xx and 5xx status codes.
        response.raise_for_status()
        result["success"] = True

    # Order matters: Timeout comes first because a connection timeout
    # is also a kind of ConnectionError.
    except requests.exceptions.Timeout as error:
        result["error"] = f"Timeout error: {error}"
        retry = True
    except (
        requests.exceptions.ConnectionError,
        requests.exceptions.ChunkedEncodingError,  # connection broke mid-reply
    ) as error:
        result["error"] = f"Connection error: {error}"
        retry = True
    except requests.exceptions.HTTPError as error:
        result["error"] = f"HTTP error: {error}"
        retry = result["status_code"] in RETRY_STATUS_CODES
    except requests.exceptions.RequestException as error:
        # Anything else from requests, such as an invalid URL.
        result["error"] = f"Request error: {error}"

    return result, retry


def fetch_url(url, timeout=DEFAULT_TIMEOUT):
    """Send a GET request and return the outcome as a dictionary.

    Temporary failures are retried. Request errors are not raised. Check
    result["success"] and, if it is False, read result["error"].
    """
    for attempt_number in range(1, MAX_ATTEMPTS + 1):
        result, retry = _attempt(url, timeout)

        if not retry or attempt_number == MAX_ATTEMPTS:
            break

        time.sleep(RETRY_DELAY_SECONDS * attempt_number)

    result["retrieved_at"] = datetime.now(timezone.utc).isoformat()
    return result