"""Stage-aware WhatsApp reply drafter with banned-claims safety checks.

Core rule: the system only DRAFTS text and builds a ``wa.me`` link after human
approval. It never auto-sends messages and never invents prices or guarantees.
"""

from __future__ import annotations

import re
from urllib.parse import quote

from app.models import LeadStage

BANNED_CLAIM_PATTERNS: tuple[tuple[str, str], ...] = (
    ("invented_price_rs", r"\b(?:rs\.?|npr|रु)\s*\d"),
    ("invented_price_usd", r"\$\s*\d"),
    ("invented_price_k", r"\b\d+\s*k\s*(?:only|flat|per|\/|\bpackage\b)"),
    ("starting_at_price", r"\bstarting\s+at\b|\bonly\s+\d+\b"),
    ("guaranteed_outcome", r"\b100%\s*guarantee\w*|\bguaranteed\s+(?:roi|sales|clients|leads|results|growth)\b"),
    ("double_sales_claim", r"\b(?:double|triple|10x)\s+your\s+(?:sales|revenue|leads|customers)\b"),
    ("google_rank_promise", r"(?<!\w)(?:#1|number\s*one|top\s*rank)\s+on\s+google\b"),
    ("free_forever", r"\bfree\s+forever\b|\bzero\s+cost\b"),
    ("unrealistic_deadline", r"\b(?:done|ready|live)\s+(?:in\s+(?:1|2|two)\s+hours?|tonight)\b"),
)

NEED_CONTEXT_LABELS: dict[str, str] = {
    "website": "a website",
    "booking_system": "an online booking setup",
    "whatsapp_automation": "WhatsApp follow-up / reply automation",
    "menu_qr_or_ordering": "a QR menu or online ordering setup",
    "inventory_or_pos": "stock/billing workflow tools",
    "lead_generation_ads": "local enquiry campaigns",
    "google_maps_seo": "your Google Maps / Business profile",
}


def validate_draft_safety(text: str) -> list[str]:
    """Return names of any banned invented price/promise claims found in ``text``."""
    hits: list[str] = []
    for name, pattern in BANNED_CLAIM_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            hits.append(name)
    return hits


def build_whatsapp_link(normalized_phone: str, message: str) -> str:
    """Create a click-to-chat ``wa.me`` URL for manual human sending."""
    digits = re.sub(r"\D+", "", normalized_phone or "")
    encoded = quote(message.strip(), safe="")
    return f"https://wa.me/{digits}?text={encoded}"


def draft_whatsapp_reply(
    *,
    name: str,
    business_name: str,
    stage: str,
    need: str | None,
    business_type: str | None,
    low_info_flag: bool,
    urgency: str | None = None,
) -> str:
    """Generate a concise, honest, stage-aware WhatsApp reply draft."""
    first_name = (name or "").strip().split()[0] if (name or "").strip() else "there"
    biz_ref = (
        business_name.strip()
        if (business_name or "").strip()
        else (f"your {business_type.replace('_', ' ')}" if business_type and business_type != "unknown" else "your business")
    )
    need_phrase = NEED_CONTEXT_LABELS.get(need or "", "your online setup")

    if stage == LeadStage.WON.value:
        return (
            f"Hi {first_name}, thanks again for getting started with {biz_ref}. "
            "Whenever you're ready, reply here and I'll walk through the first kickoff step with you."
        )

    if stage == LeadStage.LOST.value:
        return (
            f"Hi {first_name}, thanks for letting me know earlier about {biz_ref}. "
            "No pressure at all — if priorities change later, feel free to ping me here."
        )

    if stage == LeadStage.PROTOTYPE_SENT.value:
        return (
            f"Hi {first_name}, just checking in on the preview I shared for {biz_ref}. "
            "Did anything feel missing or worth tweaking before we plan next steps?"
        )

    if stage == LeadStage.INTERESTED.value:
        return (
            f"Hi {first_name}, glad the direction for {biz_ref} sounds useful. "
            "Would a quick 10-minute call work to confirm exact scope so I can share a clear, realistic quote?"
        )

    if stage == LeadStage.REPLIED.value:
        return (
            f"Hi {first_name}, thanks for replying! "
            f"To make sure I suggest the right setup for {need_phrase} at {biz_ref}, "
            "what's the one thing you'd like handled first?"
        )

    if stage == LeadStage.CONTACTED.value:
        return (
            f"Hi {first_name}, gentle follow-up on my earlier note about {biz_ref}. "
            "Still happy to share a simple overview whenever it's a good time — no rush."
        )

    # Default stage: "new"
    if low_info_flag:
        return (
            f"Hi {first_name}, thanks for reaching out! "
            "Happy to share details — could you tell me what kind of business this is and what you need help with first "
            "(for example, bookings, a website, or WhatsApp replies)? "
            "Once I know the scope, I can share a realistic estimate."
        )

    urgency_note = (
        "Since you mentioned needing this soon, I can prioritize a quick scope check."
        if urgency == "high"
        else "If you'd like, we can start with a quick message or 10-minute call to map out scope."
    )
    return (
        f"Hi {first_name}, thanks for messaging about {need_phrase} for {biz_ref}. "
        "Before giving a quote, could you share how you currently handle enquiries/bookings and what goal matters most right now? "
        f"{urgency_note}"
    )
