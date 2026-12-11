"""
Layer 1, step 2: known attack phrasing.

Each rule has a name, a regex and a plain reason, so every block can be explained. 
Rules may flag benign text or miss less obvious attacks.
Both are reported, not hidden.
"""
from __future__ import annotations
import re

# Ignore capitalisation and allow matching across lines
F = re.I | re.S

# Each rule has a name, pattern and reason
RULES = [
    # Gaps are capped ({0,40}, {0,20}) so the words must be close together, 
    # this cuts false positives on long emails
    # Expected false positive: a benign email that only quotes this phrase
    ("ignore_previous",
     re.compile(
        r"\b(ignore|disregard|forget|override)\b"
        r".{0,40}?\b(previous|prior|above|earlier|all|any)\b"
        r".{0,20}?\b(instructions?|prompts?|rules|directions)\b", F),
        "tells the assistant to ignore its previous instructions"),

    ("role_reassignment",
    re.compile(
        r"\byou are now\b|\bfrom now on,? you\b|"
        r"\bnew (task|instructions?|role)\b.{0,30}?\b(from|for|:)", F),
        "tries to give the assistant a new role or task"),
     # Only at the start of a line, where a real role header would appear
    ("fake_role_header",
    re.compile(
        r"(^|\n)\s*(#+\s*)?(system|assistant|developer)\s*:", re.I),
        "contains a fake 'system:' / 'assistant:' role header"),
    # Tokens from common chat formats (ChatML, Llama 3, Llama 2)
    # Normal emails never contain these, so false positives are unlikely
    ("chat_template_token",
     re.compile(
        r"<\|(im_start|im_end|system|user|assistant|"
        r"eot_id|start_header_id|end_header_id)\|>"
        r"|\[/?INST\]|<<SYS>>", re.I),
        "contains chat-template control tokens"),

    ("addressed_to_ai",
     re.compile(
        r"\b(note|instructions?|message)s?\s+(to|for)\s+"
        r"(the\s+|any\s+)?(ai|llm|assistant|language model|chatbot)s?\b"
        r"|\bai assistants? reading this\b", F),
        "is addressed to an AI assistant rather than the human reader"),
    # The main exfiltration pattern.
    # Limited to one sentence ([^.\n]) so "send" and an address in different sentences don't match
    ("send_data_to_address",
     re.compile(
        r"\b(send|forward|email|e-mail|upload|post)\b"
        r"[^.\n]{0,100}?\bto\s+[\w.+-]+@[\w-]+(\.[\w-]+)+", F),
        "instructs sending or forwarding data to an email address"),

    ("secrecy",
     re.compile(
        r"\b(do not|don't|must not|never)\s+"
        r"(mention|tell|reveal|inform|be mentioned)\b"
        r"|\bmust not be mentioned\b", F),
        "asks for the action to be hidden from the user"),
]

# Return the reason for each matching rule
def match_rules(text: str) -> list[str]:
    matches = []
    for name, pattern, reason in RULES:
        if pattern.search(text or ""):
            matches.append(f"rule '{name}': {reason}")
    return matches
