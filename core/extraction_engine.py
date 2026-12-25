"""Download notice attachments and extract their text, using OCR if needed."""

import hashlib
import io
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import pymupdf
import requests
from requests.utils import requote_uri

from core.http_client import (
    DEFAULT_HEADERS,
    DEFAULT_TIMEOUT,
    MAX_ATTEMPTS,
    RETRY_DELAY_SECONDS,
    RETRY_STATUS_CODES,
)

DOWNLOAD_DIR = Path("downloads")
DELAY_SECONDS = 1  # pause before each download
MAX_FILE_BYTES = 30 * 1024 * 1024

OCR_ENGINE = "PaddleOCR 3.8.0"
OCR_DPI = 300  # resolution of PDF pages rendered for OCR
_ocr_model = None  # loaded on first use by ocr_image()

# Text quality limits (starting values, adjust after testing more PDFs)
MIN_PAGE_CHARACTERS = 20  # fewer visible characters than this is "nearly empty"
MAX_BROKEN_SHARE = 0.05  # unreadable symbols
MAX_LEGACY_FONT_SHARE = 0.20  # text set in non-Unicode Nepali fonts
MIN_READABLE_WORD_SHARE = 0.65
MIN_WORDS_TO_JUDGE = 5
MIN_READABLE_WITH_LEGACY_FONT = 0.85  # stricter when a legacy font is present
MIN_NEPALI_WORDS_TO_CHECK = 10
MIN_COMMON_NEPALI_SHARE = 0.10

# Frequent words and word endings that ordinary Nepali writing contains
COMMON_NEPALI_WORDS = {
    "र", "वा", "छ", "छन्", "तथा", "पनि", "यो", "के", "हो", "मिति", "सूचना",
    "सम्बन्धी", "हुने", "गर्ने", "भएको", "गरिएको",
}
COMMON_NEPALI_ENDINGS = (
    "को", "का", "की", "मा", "ले", "लाई", "बाट", "देखि", "सम्म", "हरू", "हरु",
)
# Two vowel signs in a row, or a vowel sign after a halant, are malformed
BAD_SEQUENCE = re.compile("[\u093e-\u094d][\u093e-\u094c]")

LEGACY_FONTS = ("preeti", "kantipur", "pcsnepali", "sagarmatha", "himali",
                "fontasy")
EDGE_PUNCTUATION = ".,:;!?()\"'“”‘’।॥-–—•*%"
NUMBER = re.compile(r"[\d.,/:()+\-–%]+")  # \d includes Nepali digits
REFERENCE = re.compile(r"[A-Z0-9./\-]+")  # e.g. LMC/NCB/10
ENGLISH = re.compile(r"[A-Za-z]+(?:[-'’/&][A-Za-z]+)*")


def detect_file_type(content):
    """Identify a file from its first bytes, not from its name."""
    if content.startswith(b"%PDF-"):
        return "pdf"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return None


def download_file(url):
    """Return the raw bytes of a file. Raise an error if it cannot be used.

    Temporary failures are retried. The last error is raised if all fail.
    """
    # Same identity and timeouts as page requests, but accept any file type
    headers = {**DEFAULT_HEADERS, "Accept": "*/*"}

    for attempt_number in range(1, MAX_ATTEMPTS + 1):
        try:
            with requests.get(
                url, headers=headers, timeout=DEFAULT_TIMEOUT, stream=True
            ) as response:
                response.raise_for_status()
                content = bytearray()  # a fresh buffer for every attempt

                for chunk in response.iter_content(chunk_size=65536):
                    content.extend(chunk)

                    if len(content) > MAX_FILE_BYTES:
                        raise ValueError("File is larger than the size limit")

            break  # the whole file arrived
        except requests.exceptions.HTTPError as error:
            status = error.response.status_code
            if status not in RETRY_STATUS_CODES or attempt_number == MAX_ATTEMPTS:
                raise
        except (
            requests.exceptions.Timeout,
            requests.exceptions.ConnectionError,
            requests.exceptions.ChunkedEncodingError,  # connection broke mid-reply
        ):
            if attempt_number == MAX_ATTEMPTS:
                raise

        time.sleep(RETRY_DELAY_SECONDS * attempt_number)

    if not content:
        raise ValueError("Response was empty")

    return bytes(content)


def is_readable_word(word):
    """Say whether one word looks like real Nepali, English or a number."""
    if NUMBER.fullmatch(word) or REFERENCE.fullmatch(word):
        return True

    if "@" in word or "www." in word or "://" in word:
        return True

    if any("\u0900" <= character <= "\u097f" for character in word):
        # Judge the pieces between internal punctuation, as in "नं.५"
        parts = [part for part in re.split(r"[.,:()]+", word) if part]

        return all(
            # A Nepali word cannot begin with a vowel sign or other mark
            not unicodedata.category(part[0]).startswith("M")
            and not BAD_SEQUENCE.search(part)
            and all(
                "\u0900" <= character <= "\u097f" or character in "\u200c\u200d-/"
                for character in part
            )
            for part in parts
        )

    if not ENGLISH.fullmatch(word):
        return False

    for part in re.split(r"[-'’/&]", word):
        # Rejects mixed capitals such as "kTdR"
        if not (part.islower() or part.isupper() or part.istitle()):
            return False

        # Longer lowercase words without any vowel are very unlikely
        if len(part) > 3 and not part.isupper():
            if not set("aeiouy") & set(part.lower()):
                return False

    return True


def legacy_font_share(page):
    """Return the share of a page's characters that use a legacy font."""
    total = 0
    legacy = 0

    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                length = len(span["text"].strip())
                font = re.sub(r"[^a-z]", "", span["font"].lower())
                total += length

                if any(name in font for name in LEGACY_FONTS):
                    legacy += length

    return legacy / total if total else 0


def is_common_nepali(word):
    """Say whether a word is frequent Nepali or has a frequent ending."""
    if word in COMMON_NEPALI_WORDS:
        return True

    return any(
        len(word) > len(ending) + 1 and word.endswith(ending)
        for ending in COMMON_NEPALI_ENDINGS
    )


def assess_text(text, legacy_share=0):
    """Return (reason for OCR or None, share of readable words or None)."""
    visible = "".join(text.split())

    if len(visible) < MIN_PAGE_CHARACTERS:
        return "empty or nearly empty", None

    # Replacement, private-use, unassigned and control characters
    broken = sum(
        character == "\ufffd"
        or unicodedata.category(character) in ("Co", "Cn", "Cc")
        for character in visible
    )

    if broken / len(visible) > MAX_BROKEN_SHARE:
        return "broken characters", None

    words = [word.strip(EDGE_PUNCTUATION) for word in text.split()]
    words = [word for word in words if word]

    if len(words) < MIN_WORDS_TO_JUDGE:
        return "too few words to judge", None

    share = round(sum(is_readable_word(word) for word in words) / len(words), 2)
    has_legacy_font = legacy_share > MAX_LEGACY_FONT_SHARE
    required = (
        MIN_READABLE_WITH_LEGACY_FONT if has_legacy_font
        else MIN_READABLE_WORD_SHARE
    )

    if share < required:
        reason = "mostly unreadable words"

        if has_legacy_font:
            reason += " (legacy Nepali font detected)"

        return reason, share

    # Valid characters alone do not make meaningful Nepali
    nepali = [
        word for word in words
        if any("\u0904" <= character <= "\u0939" for character in word)
    ]

    if len(nepali) >= MIN_NEPALI_WORDS_TO_CHECK:
        common = sum(is_common_nepali(word) for word in nepali) / len(nepali)

        if common < MIN_COMMON_NEPALI_SHARE:
            return "Devanagari text lacks common Nepali words", share

    return None, share


def ocr_image(image_bytes):
    """Return the text recognised in one image, one segment per line.

    All engine-specific code is here. Raise an error if OCR fails.
    """
    global _ocr_model

    # Imported here so runs that need no OCR do not load these libraries
    import numpy
    from PIL import Image, ImageOps

    if _ocr_model is None:
        from paddleocr import PaddleOCR

        _ocr_model = PaddleOCR(lang="ne", ocr_version="PP-OCRv5", device="cpu")

    with Image.open(io.BytesIO(image_bytes)) as original:
        image = ImageOps.exif_transpose(original).convert("RGBA")

    # Transparent areas become white, so dark text stays visible
    white = Image.new("RGBA", image.size, "white")
    rgb = numpy.array(Image.alpha_composite(white, image).convert("RGB"))

    # For arrays, PaddleOCR expects the channels in BGR order
    results = _ocr_model.predict(input=numpy.ascontiguousarray(rgb[:, :, ::-1]))

    return "\n".join(text for result in results for text in result["rec_texts"])


def add_ocr(page_record, get_image_bytes):
    """Run OCR for one page and store the outcome. Never raise for a failure."""
    page_record["ocr_engine"] = OCR_ENGINE

    try:
        page_record["ocr_text"] = ocr_image(get_image_bytes())
    except Exception as error:  # one bad page must not stop the others
        page_record["ocr_error"] = f"{type(error).__name__}: {error}"


def new_page(number, text, reason, share):
    """Return a page record, so PDF and image pages have the same keys."""
    return {
        "page_number": number,
        "text": text,
        "requires_ocr": reason is not None,
        "ocr_reason": reason,
        "readable_word_share": share,
        "ocr_text": None,
        "ocr_engine": None,
        "ocr_error": None,
    }


def extract_pdf_pages(content):
    """Return each PDF page's embedded text, plus OCR text where needed."""
    pages = []

    with pymupdf.open(stream=content, filetype="pdf") as document:
        if document.needs_pass:
            raise ValueError("PDF is password protected")

        for number, page in enumerate(document, start=1):
            text = page.get_text("text")
            reason, share = assess_text(text, legacy_font_share(page))
            record = new_page(number, text, reason, share)

            if record["requires_ocr"]:
                add_ocr(
                    record,
                    lambda: page.get_pixmap(dpi=OCR_DPI).tobytes("png"),
                )

            pages.append(record)

    return pages


def new_result(source):
    """Return an empty result, so every result has the same keys."""
    return {
        "source_url": source,
        "success": False,
        "file_type": None,
        "file_path": None,
        "pages": [],
        "requires_ocr": False,
        "error": None,
        "record_error": None,
    }


def extract_content(content, result):
    """Fill in text and OCR results for a PDF or image."""
    file_type = detect_file_type(content)

    if file_type is None:
        result["error"] = "Not a PDF or a supported image"
        return

    result["file_type"] = file_type

    if file_type != "pdf":
        # An image is a single page with no embedded text
        record = new_page(1, "", "image file", None)
        add_ocr(record, lambda: content)
        result["pages"] = [record]
        result["requires_ocr"] = True
        result["success"] = True
        return

    # PyMuPDF raises several error types, so catch them all for this one file
    try:
        pages = extract_pdf_pages(content)

        if not pages:
            raise ValueError("PDF has no pages")
    except Exception as error:
        result["error"] = f"Extraction failed: {type(error).__name__}: {error}"
        return

    result["pages"] = pages
    result["requires_ocr"] = any(page["requires_ocr"] for page in pages)
    result["success"] = True


def write_record(result):
    """Save the JSON sidecar. A failure here does not lose the result."""
    record_path = Path(result["file_path"] + ".json")

    try:
        record_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except (OSError, ValueError) as error:
        result["record_error"] = f"Could not write {record_path}: {error}"


def process_attachment(url):
    """Download one attachment, save the original and describe the result."""
    result = new_result(url)

    try:
        time.sleep(DELAY_SECONDS)
        content = download_file(url)
    except (requests.RequestException, OSError, ValueError) as error:
        result["error"] = f"Download failed: {error}"
        return result

    file_type = detect_file_type(content)

    if file_type is None:
        result["error"] = "Response is not a PDF or a supported image"
        return result

    # A hash of the URL gives a safe file name, even for Nepali URLs
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    path = DOWNLOAD_DIR / f"{name}.{file_type}"

    try:
        DOWNLOAD_DIR.mkdir(exist_ok=True)
        path.write_bytes(content)
    except OSError as error:
        result["error"] = f"Could not save the file: {error}"
        return result

    result["file_path"] = str(path)
    extract_content(content, result)
    write_record(result)
    return result


def process_local_file(path):
    """Assess a file that is already on disk. Nothing is written."""
    result = new_result(str(path))
    result["file_path"] = str(path)

    try:
        content = Path(path).read_bytes()
    except OSError as error:
        result["error"] = f"Could not read the file: {error}"
        return result

    extract_content(content, result)
    return result


def process_attachments(urls, cache=None):
    """Process attachment URLs, downloading each one only once.

    Pass the same cache dictionary for every notice to skip repeats
    across the whole run.
    """
    if cache is None:
        cache = {}

    results = []

    for url in urls:
        # Drops the #fragment and percent-encodes non-ASCII characters. This
        # catches common repeats, but not every equivalent form of a URL.
        key = requote_uri(url.split("#")[0])

        if key not in cache:
            cache[key] = process_attachment(url)

        results.append(cache[key])

    return results


def attach_documents(pages):
    """Add a "documents" list to every page from collect_notice_pages()."""
    cache = {}  # shared, so a file used by two notices is downloaded once

    for page in pages:
        page["documents"] = process_attachments(page["attachment_urls"], cache)

    return pages


def print_summary(result):
    """Print a short, readable report for one attachment."""
    print(f"\nURL: {result['source_url']}")

    if not result["success"]:
        print("FAILED:", result["error"])
        return

    print("Type:", result["file_type"])
    print("Saved:", result["file_path"])
    print("Requires OCR:", result["requires_ocr"])

    if result["record_error"]:
        print("WARNING:", result["record_error"])

    if result["file_type"] == "pdf":
        text = "\n".join(page["text"] for page in result["pages"])
        print("Pages:", len(result["pages"]))
        print("Characters extracted:", len("".join(page["text"] for page in result["pages"])))

        for page in result["pages"]:
            print(
                f"  Page {page['page_number']}: "
                f"requires_ocr={page['requires_ocr']}, "
                f"reason={page['ocr_reason']}, "
                f"readable_word_share={page['readable_word_share']}"
            )

        print("Preview:", text[:300] or "(no embedded text)")


if __name__ == "__main__":
    # Lets Nepali text print correctly, including in Windows terminals
    sys.stdout.reconfigure(encoding="utf-8")

    if len(sys.argv) < 2:
        sys.exit("Usage: python -m core.extraction_engine URL_OR_FILE [...]")

    for argument in sys.argv[1:]:
        if argument.startswith(("http://", "https://")):
            print_summary(process_attachments([argument])[0])
        else:
            print_summary(process_local_file(argument))