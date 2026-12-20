"""Strict Pydantic lead extraction with deterministic offline default and pluggable LLM hook."""

from __future__ import annotations

import json
import re
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings
from app.models import ExtractionStatus

BusinessType = Literal[
    "clinic",
    "salon",
    "cafe",
    "hardware_store",
    "tuition_center",
    "retail_shop",
    "gym",
    "bakery",
    "pharmacy",
    "other",
    "unknown",
]

NeedType = Literal[
    "website",
    "booking_system",
    "whatsapp_automation",
    "menu_qr_or_ordering",
    "inventory_or_pos",
    "lead_generation_ads",
    "google_maps_seo",
    "unknown",
]

BudgetSignal = Literal["none_mentioned", "low", "medium", "high", "asking_price"]
UrgencyLevel = Literal["unknown", "low", "medium", "high"]


class LeadExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    business_type: BusinessType = "unknown"
    need: NeedType = "unknown"
    budget_signal: BudgetSignal = "none_mentioned"
    urgency: UrgencyLevel = "unknown"
    summary: str = Field(min_length=3, max_length=280)
    suggested_next_step: str = Field(min_length=3, max_length=240)
    low_info_flag: bool = False


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extraction: LeadExtraction
    status: ExtractionStatus
    provider: str
    error: str | None = None


class RawLLMCallable(Protocol):
    def __call__(self, messages: list[dict[str, str]]) -> str: ...


BUSINESS_PATTERNS: list[tuple[BusinessType, tuple[str, ...]]] = [
    (
        "clinic",
        (
            r"\bclinic\b",
            r"\bdental\b",
            r"\bdentist\b",
            r"\bdoctor\b",
            r"\bphysio\w*\b",
            r"\bdiagnostic\b",
            r"\bhospital\b",
            r"\bhealth\s*care\b",
            r"क्लिनिक",
            r"डाक्टर",
            r"अस्पताल",
        ),
    ),
    (
        "salon",
        (
            r"\bsalon\b",
            r"\bparlo(?:u)?r\b",
            r"\bbarber\b",
            r"\bbeauty\b",
            r"\bhair\s*studio\b",
            r"\bspa\b",
            r"\bnails?\b",
            r"सलुन",
            r"पार्लर",
            r"ब्युटी",
        ),
    ),
    (
        "cafe",
        (
            r"\bcaf[eé]\b",
            r"\bcoffee\b",
            r"\btea\s*house\b",
            r"\bchiya\b",
            r"\brestaurant\b",
            r"\bbistro\b",
            r"\bmomo\s*(?:spot|shop|house)?\b",
            r"\bkhaja\b",
            r"क्याफे",
            r"कफी",
            r"चिया",
            r"रेस्टुरेन्ट",
        ),
    ),
    (
        "hardware_store",
        (
            r"\bhardware\b",
            r"\bsanitary\b",
            r"\bpaints?\s*(?:shop|store|house)?\b",
            r"\bcement\b",
            r"\bplumbing\b",
            r"\belectrical\s*(?:shop|store|suppliers?)\b",
            r"\btools?\s*shop\b",
            r"\bbuilding\s*materials?\b",
            r"हार्डवेयर",
            r"सिमेन्ट",
            r"पेन्ट",
        ),
    ),
    (
        "tuition_center",
        (
            r"\btuition\b",
            r"\bcoaching\b",
            r"\bacademy\b",
            r"\binstitute\b",
            r"\bclasses\b",
            r"\bielts\b",
            r"\btraining\s*cent(?:er|re)\b",
            r"\bschool\b",
            r"ट्युसन",
            r"कोचिङ",
            r"एकेडेमी",
            r"क्लास",
        ),
    ),
    (
        "pharmacy",
        (
            r"\bpharmacy\b",
            r"\bmedical\s*(?:hall|store|shop)\b",
            r"\bchemist\b",
            r"फार्मेसी",
            r"औषधि",
        ),
    ),
    (
        "bakery",
        (
            r"\bbakery\b",
            r"\bcake\s*(?:shop|house|studio)\b",
            r"\bpastry\b",
            r"बेकरी",
            r"केक",
        ),
    ),
    (
        "gym",
        (
            r"\bgym\b",
            r"\bfitness\b",
            r"\byoga\b",
            r"\bcrossfit\b",
            r"जिम",
            r"फिटनेस",
            r"योग",
        ),
    ),
    (
        "retail_shop",
        (
            r"\bclothing\b",
            r"\bboutique\b",
            r"\bstore\b",
            r"\bshop\b",
            r"\bpasal\b",
            r"\bdokan\b",
            r"\bkirana\b",
            r"\bshowroom\b",
            r"\belectronics\b",
            r"\bmobile\s*shop\b",
            r"पसल",
            r"दोकान",
            r"किराना",
        ),
    ),
]

NEED_PATTERNS: list[tuple[NeedType, tuple[str, ...]]] = [
    (
        "booking_system",
        (
            r"\bbooking\b",
            r"\bappointments?\b",
            r"\bbook\s*(?:online|garna|slot|slots|a\s*time)?\b",
            r"\bschedule\b",
            r"\bslot\s*booking\b",
            r"\breservation\b",
            r"\badmission\s*form\b",
            r"\btrial\s*class\b",
            r"\bseat\s*booking\b",
            r"\btime\s*slot\b",
            r"बुकिङ",
            r"अपोइन्टमेन्ट",
            r"बुक",
        ),
    ),
    (
        "whatsapp_automation",
        (
            r"\bwhats\s*app\b",
            r"\bauto[\s-]*repl(?:y|ies)\b",
            r"\bchatbot\b",
            r"\bbot\b",
            r"\bautomate\b",
            r"\bautomation\b",
            r"\bfollow[\s-]*up\b",
            r"\bmessage\s*reply\b",
            r"\bmiss(?:ed)?\s*(?:leads?|enquiries|inquiries|messages?)\b",
            r"ह्वाट्सएप",
            r"अटो\s*रिप्लाई",
            r"च्याटबट",
        ),
    ),
    (
        "menu_qr_or_ordering",
        (
            r"\bqr\s*menu\b",
            r"\bdigital\s*menu\b",
            r"\bmenu\b",
            r"\bonline\s*order(?:ing|s)?\b",
            r"\bdelivery\s*order\b",
            r"\btable\s*order\b",
            r"\bpre[\s-]*order\b",
            r"\border\s*form\b",
            r"मेनु",
            r"अर्डर",
        ),
    ),
    (
        "inventory_or_pos",
        (
            r"\binventory\b",
            r"\bstock\b",
            r"\bpos\b",
            r"\bbilling\b",
            r"\binvoice\b",
            r"\bprice\s*list\b",
            r"\bcatalog(?:ue)?\b",
            r"\bkhata\b",
            r"स्टक",
            r"बिलिङ",
            r"खाता",
        ),
    ),
    (
        "lead_generation_ads",
        (
            r"\bads?\b",
            r"\bfacebook\b",
            r"\binstagram\b",
            r"\bboost\b",
            r"\bmore\s*(?:customers|patients|students|clients|leads)\b",
            r"\bmarketing\b",
            r"\bpromo\w*\b",
            r"विज्ञापन",
            r"ग्राहक",
        ),
    ),
    (
        "google_maps_seo",
        (
            r"\bgoogle\s*maps?\b",
            r"\bgbp\b",
            r"\bgoogle\s*business\b",
            r"\bgoogle\s*search\b",
            r"\bseo\b",
            r"\breviews?\b",
            r"गुगल\s*म्याप",
        ),
    ),
    (
        "website",
        (
            r"\bwebsite\b",
            r"\bweb\s*site\b",
            r"\bweb\s*page\b",
            r"\blanding\s*page\b",
            r"\bsite\b",
            r"\bonline\s*presence\b",
            r"\bportfolio\b",
            r"वेबसाइट",
        ),
    ),
]

PRICE_ASK_RE = re.compile(
    r"(?:\bprice\b|\bcost\b|\brate\b|\bcharge\w*\b|\bfee\w*\b|\bhow\s*much\b|\bquote\b|\bpackage\b|\bkati\b|\bkati\s*parcha\b|\bpaise\b|\bpaisa\b|मूल्य|कति|खर्च|रेट)",
    re.IGNORECASE,
)

LOW_BUDGET_RE = re.compile(
    r"(?:\blow\s*budget\b|\btight\s*budget\b|\bsmall\s*budget\b|\bbudget[\s-]*friendly\b|\baffordable\b|\bcheap\w*\b|\bminimal\s*cost\b|\bstudent\s*budget\b|\bunder\s*(?:rs\.?|npr)?\s*(?:[1-9]\d{0,3}|10,?000|12,?000|15,?000)\b|\b(?:5k|8k|10k|12k|15k)\b|\bsasto\b|सस्तो|कम\s*बजेट)",
    re.IGNORECASE,
)

MEDIUM_BUDGET_RE = re.compile(
    r"(?:\b(?:rs\.?|npr)\s*(?:2[0-9]|3[0-9]|4[0-9]|5[0-9]|6[0-9]|7[0-9]),?000\b|\b(?:20k|25k|30k|35k|40k|50k|60k|70k)\b|\breasonable\s*budget\b|\bmid[\s-]*range\b|\bstandard\s*package\b)",
    re.IGNORECASE,
)

HIGH_BUDGET_RE = re.compile(
    r"(?:\b(?:rs\.?|npr)\s*(?:[89]\d|\d{3,}),?000\b|\b(?:80k|90k|100k|1lakh|1\.5lakh|2lakh)\b|\blakh\b|\bfull\s*custom\b|\bbudget\s*(?:is\s*)?(?:not\s*an?\s*issue|no\s*problem|flexible|ready)\b|\bserious\s*budget\b|\blong[\s-]*term\s*retainer\b)",
    re.IGNORECASE,
)

HIGH_URGENCY_RE = re.compile(
    r"(?:\basap\b|\burgent\w*\b|\bimmediately\b|\btoday\b|\btomorrow\b|\bthis\s*week\b|\baaja\b|\baajai\b|\bbholi\b|\bturuntai\b|\bchhito\b|\bchito\b|\bopening\s*(?:on|this\s*week|in\s*\d+\s*days?)\b|\blaunching\s*(?:this\s*week|today|tomorrow)\b|\bright\s*away\b|तुरुन्तै|आजै|भोलि|छिट्टै|जरुरी)",
    re.IGNORECASE,
)

MEDIUM_URGENCY_RE = re.compile(
    r"(?:\bthis\s*month\b|\bnext\s*week\b|\bnext\s*month\b|\bwithin\s*(?:2|two|3|three|few)\s*weeks?\b|\bsoon\b|\bplanning\s*to\b|\bupcoming\b|\bfestival\b|\bdashain\b|\btihar\b|अर्को\s*हप्ता|यो\s*महिना)",
    re.IGNORECASE,
)

LOW_URGENCY_RE = re.compile(
    r"(?:\bno\s*rush\b|\bjust\s*exploring\b|\bmaybe\s*later\b|\bjust\s*checking\b|\blater\s*this\s*year\b|\bnext\s*quarter\b|\bno\s*hurry\b|\bsometime\b|हतार\s*छैन)",
    re.IGNORECASE,
)

VAGUE_ONLY_RE = re.compile(
    r"^\s*(?:hi+|hello+|hey+|namaste|hajur|yo|info|details?|price|cost|rate|rates|interested|demo|help|call\s*me|pls|please|more\s*info|send\s*details|send\s*price|kati|kati\s*ho|मूल्य|जानकारी|नमस्ते)[\s?!.,;:]*$",
    re.IGNORECASE,
)

SYSTEM_PROMPT = """You extract structured lead qualification facts from a local business owner's enquiry message.
Rules:
1. Return ONLY valid JSON matching these exact keys:
   business_type, need, budget_signal, urgency, summary, suggested_next_step, low_info_flag.
2. Never invent prices, budgets, deadlines, or business types not stated in the message.
3. If the message is vague (e.g. "price?", "details pls", "hi"), set low_info_flag=true and leave unknown fields as "unknown" / "none_mentioned" (or "asking_price" if they only asked for price).
"""


def _match_first(text: str, patterns: list[tuple[str, tuple[str, ...]]]) -> str:
    for label, regexes in patterns:
        for pattern in regexes:
            if re.search(pattern, text, re.IGNORECASE):
                return label
    return "unknown"


def _detect_budget_signal(text: str) -> BudgetSignal:
    if HIGH_BUDGET_RE.search(text):
        return "high"
    if MEDIUM_BUDGET_RE.search(text):
        return "medium"
    if LOW_BUDGET_RE.search(text):
        return "low"
    if PRICE_ASK_RE.search(text):
        return "asking_price"
    return "none_mentioned"


def _detect_urgency(text: str) -> UrgencyLevel:
    if HIGH_URGENCY_RE.search(text):
        return "high"
    if MEDIUM_URGENCY_RE.search(text):
        return "medium"
    if LOW_URGENCY_RE.search(text):
        return "low"
    return "unknown"


def extract_deterministic(
    raw_message: str,
    *,
    business_name: str = "",
) -> LeadExtraction:
    """Offline rule-based extractor that refuses to hallucinate missing fields."""
    text = (raw_message or "").strip()
    combined = f"{business_name} {text}".strip()

    business_type: BusinessType = _match_first(combined, BUSINESS_PATTERNS)  # type: ignore[assignment]
    need: NeedType = _match_first(text, NEED_PATTERNS)  # type: ignore[assignment]
    budget_signal = _detect_budget_signal(text)
    urgency = _detect_urgency(text)

    words = [w for w in re.split(r"\s+", text) if w]
    is_vague_phrase = bool(VAGUE_ONLY_RE.match(text)) or (
        len(words) <= 4 and business_type == "unknown" and need == "unknown"
    )
    missing_core_context = need == "unknown" and (
        business_type == "unknown" or len(words) <= 6
    )
    low_info_flag = is_vague_phrase or missing_core_context

    if low_info_flag:
        if business_type == "unknown":
            summary = f"Low-info enquiry: '{_truncate(text, 80)}' — missing business type and specific goal."
        else:
            summary = (
                f"Low-info enquiry from a {business_type.replace('_', ' ')}: "
                f"'{_truncate(text, 80)}' — specific need not stated yet."
            )
        suggested_next_step = (
            "Ask 1–2 short clarifying questions about what they want to fix first before sharing any estimate."
        )
    else:
        biz_label = business_type.replace("_", " ") if business_type != "unknown" else "local business"
        need_label = need.replace("_", " ") if need != "unknown" else "general digital enquiry"
        parts = [f"{biz_label.capitalize()} asking about {need_label}"]
        if urgency != "unknown":
            parts.append(f"urgency: {urgency}")
        if budget_signal != "none_mentioned":
            parts.append(f"budget signal: {budget_signal.replace('_', ' ')}")
        summary = f"{parts[0]} ({', '.join(parts[1:])})." if len(parts) > 1 else f"{parts[0]}."
        suggested_next_step = _suggest_next_step(need, urgency, budget_signal)

    return LeadExtraction(
        business_type=business_type,
        need=need,
        budget_signal=budget_signal,
        urgency=urgency,
        summary=_truncate(summary, 280),
        suggested_next_step=_truncate(suggested_next_step, 240),
        low_info_flag=low_info_flag,
    )


def _suggest_next_step(need: NeedType, urgency: UrgencyLevel, budget_signal: BudgetSignal) -> str:
    if urgency == "high":
        return "Review and reply promptly on WhatsApp to confirm scope and suggest a quick 10-minute call."
    if need == "booking_system":
        return "Ask how many services/staff slots they manage and how bookings come in today."
    if need == "whatsapp_automation":
        return "Ask what repeat questions customers message most often before proposing a workflow."
    if need == "menu_qr_or_ordering":
        return "Ask whether they need view-only QR menu or full WhatsApp order handoff."
    if need == "inventory_or_pos":
        return "Ask roughly how many SKUs they track and whether they currently use notebooks or Excel."
    if need == "google_maps_seo":
        return "Check if their Google Business listing is already claimed and send a short audit checklist."
    if need == "lead_generation_ads":
        return "Ask which single service/offer they want more enquiries for and their target area."
    if budget_signal == "asking_price":
        return "Confirm scope details first so you can share a grounded range rather than a blind quote."
    return "Send a short tailored follow-up asking about their current setup and goal."


def _truncate(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def extract_with_llm_and_repair(
    raw_message: str,
    llm_call: RawLLMCallable,
    *,
    business_name: str = "",
) -> LeadExtraction:
    """Call a pluggable LLM backend with strict Pydantic validation and 1 repair retry."""
    user_content = f"Business name: {business_name or '(not provided)'}\nMessage: {raw_message}"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    last_error: Exception | None = None
    last_output = ""
    for attempt in range(2):
        if attempt == 1:
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
                {"role": "assistant", "content": last_output},
                {
                    "role": "user",
                    "content": (
                        f"Your previous output failed JSON/schema validation: {last_error}. "
                        "Reply with ONLY a corrected JSON object matching the exact schema."
                    ),
                },
            ]
        last_output = llm_call(messages)
        try:
            payload = json.loads(_strip_json_fences(last_output))
            return LeadExtraction.model_validate(payload)
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            last_error = exc

    raise ValueError(f"LLM extraction failed after 1 repair retry: {last_error}")


def make_http_llm_caller(settings: Settings) -> RawLLMCallable:
    """Create a caller for local Ollama (/api/chat) or OpenAI-compatible (/v1/chat/completions)."""

    def _call(messages: list[dict[str, str]]) -> str:
        timeout = httpx.Timeout(settings.llm_timeout_seconds)
        headers = {"Content-Type": "application/json"}
        if settings.llm_api_key:
            headers["Authorization"] = f"Bearer {settings.llm_api_key}"

        if settings.llm_provider == "ollama":
            url = f"{settings.llm_base_url}/api/chat"
            body = {"model": settings.llm_model, "messages": messages, "stream": False, "format": "json"}
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, json=body, headers=headers)
                resp.raise_for_status()
                return str(resp.json()["message"]["content"])

        if settings.llm_provider == "openai_compat":
            url = f"{settings.llm_base_url}/v1/chat/completions"
            body = {
                "model": settings.llm_model,
                "messages": messages,
                "temperature": 0,
                "response_format": {"type": "json_object"},
            }
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, json=body, headers=headers)
                resp.raise_for_status()
                return str(resp.json()["choices"][0]["message"]["content"])

        raise ValueError(f"Unsupported LLM_PROVIDER: {settings.llm_provider}")

    return _call


def run_extraction(
    raw_message: str,
    *,
    business_name: str = "",
    settings: Settings | None = None,
    llm_call: RawLLMCallable | None = None,
) -> ExtractionResult:
    """Run extraction using configured provider; never loses data on failure."""
    provider = settings.llm_provider if settings else "deterministic"

    if llm_call is not None or provider in {"ollama", "openai_compat"}:
        active_provider = "custom_llm" if llm_call is not None else provider
        caller = llm_call if llm_call is not None else make_http_llm_caller(settings)  # type: ignore[arg-type]
        try:
            extraction = extract_with_llm_and_repair(raw_message, caller, business_name=business_name)
            status = ExtractionStatus.NEEDS_REVIEW if extraction.low_info_flag else ExtractionStatus.OK
            return ExtractionResult(extraction=extraction, status=status, provider=active_provider)
        except Exception as exc:
            fallback = extract_deterministic(raw_message, business_name=business_name)
            return ExtractionResult(
                extraction=fallback,
                status=ExtractionStatus.FAILED_FALLBACK,
                provider=f"{active_provider}->deterministic",
                error=str(exc),
            )

    try:
        extraction = extract_deterministic(raw_message, business_name=business_name)
        status = ExtractionStatus.NEEDS_REVIEW if extraction.low_info_flag else ExtractionStatus.OK
        return ExtractionResult(extraction=extraction, status=status, provider="deterministic")
    except Exception as exc:
        safe = LeadExtraction(
            summary="Extraction failed; raw enquiry preserved for manual review.",
            suggested_next_step="Read the raw message manually before replying.",
            low_info_flag=True,
        )
        return ExtractionResult(
            extraction=safe,
            status=ExtractionStatus.FAILED_FALLBACK,
            provider="deterministic_error",
            error=str(exc),
        )
