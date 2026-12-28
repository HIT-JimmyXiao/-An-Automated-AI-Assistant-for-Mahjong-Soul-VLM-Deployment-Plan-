"""Display language only. Keep action identifiers and game OCR independent."""
_language = "zh"

def set_language(code):
    global _language
    if code not in ("zh", "en"):
        raise ValueError("Expected zh or en")
    _language = code

def is_en():
    return _language == "en"

def choose(zh, en):
    return en if is_en() else zh
