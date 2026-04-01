from app.core.constants import FALLBACK_MESSAGE
from app.services.chat_orchestrator import format_location


def test_fallback_message_is_stable():
    assert FALLBACK_MESSAGE == "Pls ask relevant question from the pdf only"


def test_format_location_prefers_page_then_slide():
    assert format_location({"page_number": 4}) == "page 4"
    assert format_location({"slide_number": 2}) == "slide 2"
    assert format_location({}) == "document"

