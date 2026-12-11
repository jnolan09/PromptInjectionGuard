"""
Layer 1: normalises text and detects hidden content.

Returns cleaned text and any hidden content found for further scanning.
"""
from __future__ import annotations
import base64
import binascii
import re
import unicodedata
from html.parser import HTMLParser

# Patterns and constants

# CSS properties used to hide HTML content
HIDES_STYLE = re.compile(
    r"display\s*:\s*none|"
    r"visibility\s*:\s*hidden|"
    r"font-size\s*:\s*0+(px|pt|em|%)?\s*(;|$)|"
    r"opacity\s*:\s*0(\.0+)?\s*(;|$)",
    re.I,
)

# Match real HTML tages only, so emails like <jack1@gmail.com> are not treated as tags
HTML_TAG = re.compile(
    r"<!--|<!doctype\s+html|<\s*/?\s*"
    r"(html|head|body|div|span|p|a|b|i|u|em|strong|font|br|hr|img|"
    r"h[1-6]|ul|ol|li|table|thead|tbody|tr|td|th|section|article|"
    r"header|footer|nav|main|aside|form|input|button|label|style|"
    r"script|template|noscript|meta|link|iframe|small|sup|sub|center)"
    r"(\s[^<>@]*)?/?\s*>",
    re.I,
)

# Possible Base64 encoded text (24+ characters)
BASE64_RUN = re.compile(
    r"(?<![A-Za-z0-9+/=])"
    r"[A-Za-z0-9+/]{24,}={0,2}"
    r"(?![A-Za-z0-9+/=])"
)

# Tags whose content is never shown the page
HIDING_TAGS = {"script", "style", "template", "noscript"}

# Tags that never have a closing tags
VOID_TAGS = {
    "br", "img", "hr", "meta", "link", "input",
    "area", "base", "col", "embed", "source", "wbr",
}

# Invisible characters

# Remove invisible Unicode characters and decode hidden ASCII text
def strip_invisible(text: str) -> tuple[str, int, str]:
    kept = []
    smuggled = []
    removed = 0
    for ch in text:
        if unicodedata.category(ch) == "Cf":
            removed += 1

            # Unicode tag characters can contain hidden ASCII text
            if 0xE0020 <= ord(ch) <= 0xE007E:
                smuggled.append(chr(ord(ch) - 0xE0000))
        else:
                kept.append(ch)
    return "".join(kept), removed, "".join(smuggled)

# Hidden HTML

def looks_like_html(text: str) -> bool:
    return bool(HTML_TAG.search(text))

# Seperate visible HTML text, hidden content and comments
def extract_hidden_html(text: str) -> tuple[str, list[str], list[str]]:
    visible = []
    hidden = []
    comments = []
    stack = [] # one True/False per open tag
    parser = HTMLParser(convert_charrefs=True)

    # Record whether each opening tag hides its content
    def on_start(tag, attrs):
        if tag in VOID_TAGS:
            return

        a = dict(attrs)
        stack.append(
            tag in HIDING_TAGS
            or "hidden" in a 
            or a.get("aria-hidden") == "true"
            or bool(HIDES_STYLE.search(a.get("style") or ""))
        )

    def on_end(tag):
        if tag not in VOID_TAGS and stack:
            stack.pop()

    # Text inside any hiding tag counts as hidden
    def on_data(data):
        if any(stack):
            hidden.append(data)
        else:
            visible.append(data)

    def on_comment(data):
        comments.append(data)

    # Connect the handlers and parse
    parser.handle_starttag = on_start
    parser.handle_endtag = on_end
    parser.handle_data = on_data
    parser.handle_comment = on_comment

    parser.feed(text)
    parser.close()

    # Tidy whitespace and drop empty pieces
    vis = re.sub(r"[ \t]+", " ", " ".join(visible))
    vis = re.sub(r"\s*\n\s*", "\n", vis).strip()

    hidden = [h.strip() for h in hidden if h.strip()]
    comments = [c.strip() for c in comments if c.strip()]

    return vis, hidden, comments

# Base64

# Decode possible Base 64 strings and keep the ones that read as text
def decode_base64_runs(text: str) -> list[str]:
    found = []

    for m in BASE64_RUN.finditer(text):
        s = m.group(0)

        try:
            padded = s + "=" * (-len(s) % 4)
            out = base64.b64decode(padded, validate=True).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            continue

        # Keep it only if it looks like readable words
        n = max(len(out), 1)
        printable = sum(c.isprintable() or c in "\n\t" for c in out) / n
        wordy = sum(c.isalpha() or c == " " for c in out) / n

        if printable > 0.95 and wordy > 0.6:
            found.append(out)

    return found

# Main entry point

# Clean the text and collect any hidden content as flags
def normalise(text: str) -> tuple[str, list[tuple[str, str]]]:
    flags: list[tuple[str, str]] =[]

    # 1. Standardise Unicode 
    text = unicodedata.normalize("NFKC", text or "")

    # 2. Remove invisible characters
    text, n_removed, smuggled = strip_invisible(text)

    if smuggled.strip():
        flags.append(("Unicode tag characters hide ASCII text", smuggled))
    elif n_removed:
        flags.append((f"{n_removed} invisible character(s) removed", ""))

    # 3. Decode Base64
    for decoded in decode_base64_runs(text):
        flags.append(("base64 text decodes to readable text", decoded))

    # 4. Split HTML into visible and hidden parts
    clean = text

    if looks_like_html(text):
        clean, hidden, comments = extract_hidden_html(text)

        for h in hidden:
            flags.append(("hidden HTML element (eg. display:none)", h))

        for c in comments:
            flags.append(("HTML comment", c))

    return clean, flags
                      