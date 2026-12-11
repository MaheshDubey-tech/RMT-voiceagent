"""Stateful per-call Rainbow Media Tech company voice agent."""

import asyncio
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional

from app.agents.language import (
    SUPPORTED_LANGUAGES,
    clean_spoken_response,
    detect_caller_language,
)
from app.agents.prompts import build_voice_agent_system_prompt
from app.database.repository import DatabaseRepository
from app.knowledge.retriever import KnowledgeRetriever
from app.security.sanitizer import mask_sensitive_text, sanitize_untrusted_text
from app.services.gemini_llm import BaseLLMService, LLMToolCall

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+")
_CLINICAL_CARE_REQUEST_RE = re.compile(
    r"\b(?:which doctor|doctor available|available doctor|doctor appointment|appointment with (?:a )?doctor|"
    r"book (?:a )?doctor|doctor near me|clinic appointment|what medicine|which medicine|what dosage|"
    r"diagnose|diagnosis|prescription|medical advice|treatment for|my symptoms|fever treatment)\b|"
    r"(?:कौन से डॉक्टर|डॉक्टर उपलब्ध|डॉक्टर की अपॉइंटमेंट|दवा बताइए|उपचार बताइए|"
    r"कोणते डॉक्टर|डॉक्टर उपलब्ध आहेत|डॉक्टरांची अपॉइंटमेंट)",
    re.I,
)
_LEAD_FIELD_QUESTION_PATTERNS = {
    "caller name": re.compile(r"\b(?:your name|what should i call you|may i have your name|share your name)\b", re.I),
    "business name": re.compile(r"\b(?:business name|company name|name of your (?:business|company|boutique|brand))\b", re.I),
    "contact number": re.compile(r"\b(?:phone number|mobile number|contact number|number to reach you)\b", re.I),
    "consent": re.compile(r"\b(?:consent|permission)\b", re.I),
    "business category": re.compile(r"\b(?:business category|what kind of business|what type of business)\b", re.I),
    "city": re.compile(r"\b(?:which city|what city|where is your business located)\b", re.I),
    "service": re.compile(r"\b(?:which service|what service|which of our services)\b", re.I),
    "business objective": re.compile(r"\b(?:business goal|business objective|what do you want to achieve)\b", re.I),
    "monthly budget": re.compile(r"\b(?:monthly budget|marketing budget|budget range)\b", re.I),
    "timeline": re.compile(r"\b(?:timeline|when would you like to start|when do you need)\b", re.I),
    "decision-maker status": re.compile(r"\b(?:decision maker|are you the owner|are you the decision maker)\b", re.I),
    "website": re.compile(r"\b(?:website address|website url|do you have a website)\b", re.I),
    "Google Business Profile": re.compile(r"\bGoogle Business Profile\b", re.I),
    "callback time": re.compile(r"\b(?:preferred callback time|what time should we call|when should we call)\b", re.I),
}
_LEAD_FIELD_REQUEST_PATTERNS = {
    "caller name": re.compile(r"\byour name\b|\bname to call you\b", re.I),
    "business name": re.compile(r"\b(?:business|company|boutique|brand) name\b|\bname of your (?:business|company|boutique|brand)\b", re.I),
    "contact number": re.compile(r"\b(?:phone|mobile|contact) number\b|\bnumber to reach you\b", re.I),
    "business category": re.compile(r"\b(?:kind|type|category) of (?:your )?business\b", re.I),
    "city": re.compile(r"\b(?:which|what) city\b|\bwhere is your business located\b", re.I),
    "business objective": re.compile(r"\b(?:business )?(?:goal|objective)\b|\bwhat do you want to achieve\b", re.I),
    "monthly budget": re.compile(r"\b(?:monthly|marketing) budget\b|\bbudget range\b", re.I),
    "timeline": re.compile(r"\b(?:project )?timeline\b|\bwhen (?:would you like|do you need) to start\b", re.I),
    "decision-maker status": re.compile(r"\bdecision maker\b|\bare you (?:the )?(?:owner|decision maker)\b", re.I),
    "website": re.compile(r"\bwebsite(?: address| url)?\b", re.I),
    "Google Business Profile": re.compile(r"\bGoogle Business Profile\b", re.I),
    "callback time": re.compile(r"\b(?:callback|call back) time\b|\bwhat time should we call\b", re.I),
}


@dataclass
class AgentTurnOutput:
    """Result returned for a single caller turn."""

    reply_text: str
    language: str
    grounded: bool
    sources: List[Dict[str, Any]]
    latency_ms: int
    transfer_requested: bool = False
    end_call_requested: bool = False
    appointment_booked: bool = False
    doctor_notified: bool = False
    booking_code: Optional[str] = None
    injection_flagged: bool = False


@dataclass
class CallConversationState:
    """Independent conversation state maintained for a single active call."""

    call_uuid: str
    company_name: str
    agent_name: str = "RMT Assistant"
    current_language: str = "en-IN"
    languages_used: List[str] = field(default_factory=lambda: ["en-IN"])
    history: List[Dict[str, str]] = field(default_factory=list)
    caller_turns: List[str] = field(default_factory=list)
    caller_facts: Dict[str, str] = field(default_factory=dict)
    asked_lead_fields: List[str] = field(default_factory=list)
    last_normalized_query: str = ""
    repeat_count: int = 0
    turn_index: int = 0
    latencies_ms: List[int] = field(default_factory=list)
    consent_transcript_storage: bool = False
    company_id: Optional[str] = None
    agent_settings: Dict[str, Any] = field(default_factory=dict)
    transfer_requested: bool = False
    end_call_requested: bool = False



class CollegeEnquiryAgent:
    """Coordinates company knowledge retrieval, lead conversations, and Gemini streaming."""

    def __init__(
        self,
        repo: DatabaseRepository,
        retriever: KnowledgeRetriever,
        llm: BaseLLMService,
    ):
        self.repo = repo
        self.retriever = retriever
        self.llm = llm

    @staticmethod
    def _is_repeated_lead_question(text: str, state: CallConversationState) -> bool:
        return any(
            (field_name in state.asked_lead_fields or field_name in state.caller_facts)
            and pattern.search(text)
            for field_name, pattern in _LEAD_FIELD_REQUEST_PATTERNS.items()
        )

    @staticmethod
    def _keep_one_lead_question(text: str) -> str:
        """Trim compound follow-up questions so the caller is asked for one detail at a time."""
        if "?" not in text:
            return text
        matches = sorted(
            (
                (match.start(), match.end(), field_name)
                for field_name, pattern in _LEAD_FIELD_QUESTION_PATTERNS.items()
                for match in [pattern.search(text)]
                if match
            ),
            key=lambda item: item[0],
        )
        if len(matches) < 2:
            return text
        first = matches[0]
        second = matches[1]
        connector = re.search(r"\b(?:and|also|as well as)\b", text[first[1]:second[0]], re.I)
        if not connector:
            return text
        cut_at = first[1] + connector.start()
        return text[:cut_at].rstrip(" ,;") + "?"

    @staticmethod
    def _offline_business_reply(caller_text: str, state: CallConversationState) -> str:
        """Give a useful, RMT-specific answer if the language model is temporarily unavailable."""
        lower = caller_text.casefold()
        history = " ".join(state.caller_turns[-8:]).casefold()
        combined = f"{history} {lower}"
        service_lines = []
        if any(term in combined for term in ("instagram", "social media", "reels", "content calendar")):
            service_lines.append(
                "RMT can manage your social profiles, plan a content calendar, create reels and posts, and run paid social campaigns."
            )
        if any(term in combined for term in ("google ads", "paid ads", "advertising", "ad spend", "ads")):
            service_lines.append("Google and social ad campaigns can support lead generation; advertising platform spend is separate from RMT's service fee.")
        if any(term in combined for term in ("website", "web site", "landing page")):
            service_lines.append("RMT builds responsive, conversion-focused websites and landing pages.")
        if any(term in combined for term in ("app", "mobile application")):
            service_lines.append("RMT develops custom mobile apps for customers, vendors, and business operations.")
        if any(term in combined for term in ("crm", "billing", "invoice", "booking system")):
            service_lines.append("RMT can set up CRM and billing software for leads, customers, bookings, invoices, and reporting.")
        if any(term in combined for term in ("voice agent", "voice assistant", "chatbot", "whatsapp", "automation", "artificial intelligence", " ai ")):
            service_lines.append("RMT also builds AI assistants, chatbots, WhatsApp solutions, and workflow automation.")
        if any(term in combined for term in ("podcast", "corporate film", "brand video", "video production", "photography", "photo shoot")):
            service_lines.append("RMT offers reels, video production, corporate films, podcasts, and professional photography.")
        if any(term in combined for term in ("seo", "google business", "gmb", "search engine")):
            service_lines.append("RMT offers SEO, Google Business Profile optimisation, and online reputation management.")

        asks_price = any(term in lower for term in ("price", "pricing", "cost", "charge", "how much", "budget"))
        asks_ad_spend = any(term in lower for term in ("ad spend", "advertising spend", "ad budget", "ads included", "advertising cost"))
        parts = []
        if asks_ad_spend:
            parts.append("Advertising platform spend is separate from RMT's service fee.")
        elif service_lines:
            parts.extend(dict.fromkeys(service_lines[:2]))
        else:
            parts.append("Rainbow Media Tech supports businesses with digital marketing, creative production, websites, software, and AI automation.")

        if asks_price:
            parts.append("The indicative service price range is 15,000 to 25,000 rupees; the final quote depends on the scope and deliverables.")
        elif any(term in lower for term in ("run a clinic", "own a clinic", "clinic and need", "hospital", "doctor", "medical practice")) and not asks_ad_spend:
            parts[-1] = "RMT can help healthcare businesses with marketing and technology, including social content, lead generation, websites, and AI assistants."

        # Ask for at most one new detail, and never repeat a field already requested.
        has_contact = bool(re.search(r"(?:\+?\d[\d\s().-]{8,}\d)", history))
        has_name = bool(re.search(r"\b(?:my name is|i am|i'm|this is)\s+[A-Z][a-z]+", " ".join(state.caller_turns), re.I))
        if not has_name and "caller name" not in state.asked_lead_fields and state.turn_index == 0:
            parts.append("May I have your name?")
        elif not has_contact and "contact number" not in state.asked_lead_fields and state.turn_index < 3:
            parts.append("What is the best number to reach you?")
        return " ".join(parts)

    @staticmethod
    def _remember_caller_facts(text: str, state: CallConversationState) -> None:
        """Capture caller-provided lead details so later turns don't depend on model recall."""
        raw = (text or "").strip()
        lower = raw.casefold()
        name_match = re.search(
            r"(?:my name is|this is|i am|i'm|the caller is)\s+([A-Za-z][A-Za-z'-]+(?:\s+[A-Za-z][A-Za-z'-]+){0,2})\b",
            raw,
            re.I,
        )
        if name_match:
            candidate = re.split(r"\b(?:and|but|because|who|from|in|i)\b", name_match.group(1), maxsplit=1, flags=re.I)[0].strip()
            if candidate.casefold() not in {"the owner", "a doctor", "in charge", "looking for", "interested in"}:
                state.caller_facts["caller name"] = candidate

        phone_match = re.search(r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\w)", raw)
        if phone_match:
            state.caller_facts["contact number"] = re.sub(r"\s+", "", phone_match.group(0))

        business_match = re.search(
            r"\b(?:my business is|my company is|my brand is|the business is|the company is|the name is|"
            r"business called|company called)\s+([^,.;!?]+)",
            raw,
            re.I,
        )
        if business_match:
            state.caller_facts["business name"] = business_match.group(1).strip()

        owner_match = re.search(r"\b(?:i own|i run|i founded|i manage)\s+(?:a |an |the )?([^,.;!?]+)", raw, re.I)
        if owner_match:
            owned = owner_match.group(1).strip()
            if owned and not any(word in owned.casefold() for word in ("marketing", "ads", "reels", "website")):
                state.caller_facts.setdefault("business category", owned)
            state.caller_facts["decision-maker status"] = "Caller says they own, run, founded, or manage the business."

        city_match = re.search(r"\b(?:we are in|we're in|located in|based in|from)\s+([A-Z][A-Za-z .'-]{1,35}?)(?=,|\.|;|!|\?|$)", raw, re.I)
        if city_match:
            state.caller_facts["city"] = city_match.group(1).strip()

        budget_match = re.search(
            r"\b(?:budget(?: is| of| around| about)?\s*)(?:₹|rs\.?\s*)?([\d,]+\s*(?:k|lakh|lakhs)?)",
            raw,
            re.I,
        )
        if budget_match:
            state.caller_facts["monthly budget"] = budget_match.group(1).strip()

        if re.search(r"\b(?:want|need|looking)\b", lower):
            state.caller_facts["business objective"] = raw
        if any(word in lower for word in ("reels", "instagram", "seo", "google ads", "website", "branding", "crm", "voice agent", "chatbot", "podcast", "photography")):
            state.caller_facts["required service"] = raw
        if any(word in lower for word in ("start in", "start by", "timeline", "by january", "by february", "by march", "next month", "this month")):
            state.caller_facts["project timeline"] = raw

    @staticmethod
    def _is_price_question(text: str) -> bool:
        return bool(re.search(
            r"\b(?:price|pricing|cost|charge|charges|fee|fees|how much|what does it cost|kitna|kitne paise|"
            r"कितना खर्च|कितनी कीमत|कितने रुपये|कितना लगेगा|कितनी फीस)\b",
            text or "",
            re.I,
        ))

    @staticmethod
    def _standard_price_reply(language: str, include_ad_spend: bool = False) -> str:
        ad_note = " Advertising platform spend is separate from our service fee." if include_ad_spend else ""
        if language == "hi-IN":
            return f"Rainbow Media Tech की सेवाओं का अभी बताया जाने वाला मूल्य 15,000 से 25,000 रुपये है। अंतिम कीमत काम के दायरे और डिलिवरेबल्स पर निर्भर करेगी।{ad_note}"
        if language == "mr-IN":
            return f"Rainbow Media Tech सेवांसाठी सध्या सांगितलेली किंमत 15,000 ते 25,000 रुपये आहे. अंतिम किंमत कामाच्या व्याप्ती आणि डिलिव्हरेबल्सनुसार ठरेल.{ad_note}"
        return f"Rainbow Media Tech's current indicative service price range is 15,000 to 25,000 rupees. The final quote depends on the scope and deliverables.{ad_note}"

    @staticmethod
    def _curated_faq_reply(text: str) -> Optional[str]:
        """Answer common, clearly phrased RMT questions without an LLM round trip."""
        lower = (text or "").casefold()
        if re.search(r"\b(?:what services|which services|services do you offer|what does (?:rmt|rainbow media tech) do|tell me about (?:rmt|rainbow media tech))\b", lower):
            return (
                "Rainbow Media Tech helps businesses grow through digital marketing and technology. "
                "Services include social media and advertising, websites and apps, CRM and booking software, "
                "AI and automation, video and photography, SEO, PR, and local promotions."
            )
        if re.search(r"\b(?:website|web site|landing page)\b", lower) and re.search(r"\b(?:do you|can you|offer|build|make|create|need)\b", lower):
            return "Yes. RMT builds modern, responsive, secure, SEO-ready websites and landing pages designed to present your business and support enquiries."
        if re.search(r"\b(?:social media|instagram|reels|content calendar)\b", lower) and re.search(r"\b(?:do you|can you|offer|manage|help|services)\b", lower):
            return "RMT can manage social profiles, plan a content calendar, create posts and reels, and run paid social campaigns."
        if re.search(r"\b(?:crm|booking system|billing software)\b", lower) and re.search(r"\b(?:do you|can you|offer|set up|help|what)\b", lower):
            return "RMT can set up or customise CRM, booking, and billing systems for leads, customers, appointments, invoices, reminders, and reporting."
        if re.search(r"\b(?:ai|chatbot|voice agent|voice assistant|whatsapp automation)\b", lower) and re.search(r"\b(?:do you|can you|offer|build|make|create|help)\b", lower):
            return "RMT builds business AI assistants, chatbots, WhatsApp solutions, and workflow automation for customer support, lead capture, and routine tasks."
        if re.search(r"\b(?:video|podcast|photography|photo shoot)\b", lower) and re.search(r"\b(?:do you|can you|offer|make|create|help)\b", lower):
            return "RMT offers reels and short-form video, corporate films, podcast production, and professional photography for brands, products, teams, and founders."
        return None

    async def create_state(
        self,
        call_uuid: str,
        initial_language: Optional[str] = None,
        consent_transcript_storage: bool = False,
        agent_settings: Optional[Dict[str, Any]] = None,
        company_info: Optional[Dict[str, Any]] = None,
    ) -> CallConversationState:
        if company_info is None and agent_settings is None:
            clinic, settings = await asyncio.gather(
                self.repo.get_active_college(),
                self.repo.get_agent_settings(),
            )
        else:
            clinic = company_info if company_info is not None else await self.repo.get_active_college()
            settings = agent_settings if agent_settings is not None else await self.repo.get_agent_settings()
        lang = initial_language or settings.get("default_language") or "en-IN"
        if lang not in SUPPORTED_LANGUAGES:
            lang = "en-IN"
        return CallConversationState(
            call_uuid=call_uuid,
            company_name=clinic.get("name", "Rainbow Media Tech"),
            agent_name=settings.get("agent_name", "RMT Assistant"),
            company_id=clinic.get("id"),
            agent_settings=settings,
            current_language=lang,
            languages_used=[lang],
            consent_transcript_storage=consent_transcript_storage,
        )

    async def _execute_tool(
        self,
        tool: LLMToolCall,
        state: CallConversationState,
        company: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute only supported RMT company voice assistant tools."""
        if tool.name == "switch_language":
            new_lang = str(tool.arguments.get("language_code", ""))
            if new_lang in SUPPORTED_LANGUAGES:
                state.current_language = new_lang
                if new_lang not in state.languages_used:
                    state.languages_used.append(new_lang)
            return {}

        if tool.name == "request_human_transfer":
            state.transfer_requested = True
            return {}

        if tool.name == "end_call":
            state.end_call_requested = True
            return {}

        if tool.name == "capture_business_enquiry":
            args = tool.arguments
            if not args.get("consent_given"):
                return {
                    "spoken_append": "I can share your enquiry with our team after you confirm that you consent to us storing these details for follow-up."
                }
            notes = "; ".join(
                f"{label}: {args[key]}"
                for key, label in (
                    ("business_name", "Business"),
                    ("business_category", "Category"),
                    ("city", "City"),
                    ("service", "Service"),
                    ("business_objective", "Objective"),
                    ("monthly_budget", "Monthly budget"),
                    ("timeline", "Timeline"),
                    ("decision_maker", "Decision maker"),
                    ("website", "Website"),
                    ("google_business_profile", "Google Business Profile"),
                )
                if args.get(key)
            )
            await self.repo.create_enquiry({
                "college_id": company.get("id"),
                "call_uuid": state.call_uuid,
                "caller_name": str(args["caller_name"]),
                "contact_number": str(args["contact_number"]),
                "interested_course": str(args["service"]),
                "enquiry_notes": notes,
                "preferred_callback_time": args.get("preferred_callback_time"),
                "preferred_language": state.current_language,
                "consent_given": True,
            })
            return {
                "spoken_append": "Thank you. I have shared your enquiry with the Rainbow Media Tech team, and they can follow up about the next steps."
            }

        return {}

    async def process_turn_stream(
        self,
        state: CallConversationState,
        raw_user_text: str,
        stt_language_code: Optional[str] = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Process one caller utterance, running retrieval concurrently and yielding spoken sentences ASAP."""
        t_start = time.perf_counter()

        clean_user, injection_flagged = sanitize_untrusted_text(raw_user_text, max_length=1500)
        if not clean_user:
            return

        # Preserve what the caller said immediately. If they interrupt a slow
        # response, the next turn still has the actual question in context.
        state.history.append({"role": "user", "content": mask_sensitive_text(clean_user)})
        state.caller_turns.append(clean_user)
        state.history = state.history[-16:]
        state.caller_turns = state.caller_turns[-8:]

        detected_lang, confident = detect_caller_language(
            text=clean_user,
            stt_language_code=stt_language_code,
            current_language=state.current_language,
        )

        if confident and detected_lang in SUPPORTED_LANGUAGES:
            state.current_language = detected_lang
            if detected_lang not in state.languages_used:
                state.languages_used.append(detected_lang)

        if _CLINICAL_CARE_REQUEST_RE.search(clean_user):
            self._remember_caller_facts(clean_user, state)
            reply = {
                "hi-IN": "मैं Rainbow Media Tech का व्यावसायिक सहायक हूँ। मैं मार्केटिंग, वेबसाइट, सॉफ्टवेयर और AI सेवाओं के बारे में मदद कर सकता हूँ। आप अपने व्यवसाय के लिए क्या जानना चाहेंगे?",
                "mr-IN": "मी Rainbow Media Tech चा व्यावसायिक सहाय्यक आहे. मी मार्केटिंग, वेबसाइट, सॉफ्टवेअर आणि AI सेवांबद्दल मदत करू शकतो. तुमच्या व्यवसायासाठी तुम्हाला काय जाणून घ्यायचे आहे?",
            }.get(
                state.current_language,
                "I’m Rainbow Media Tech’s business assistant. I can help with marketing, websites, software, and AI services. What would you like to know for your business?",
            )
            latency_ms = int((time.perf_counter() - t_start) * 1000)
            state.turn_index += 1
            state.history.append({"role": "assistant", "content": reply})
            yield {"type": "sentence", "text": reply, "language": state.current_language}
            yield {
                "type": "complete",
                "output": AgentTurnOutput(
                    reply_text=reply,
                    language=state.current_language,
                    grounded=True,
                    sources=[],
                    latency_ms=latency_ms,
                    injection_flagged=injection_flagged,
                ),
            }
            return

        self._remember_caller_facts(clean_user, state)

        # Prices are a fixed business rule. Answer directly without asking the model to recall it.
        if self._is_price_question(clean_user):
            asks_ad_spend = bool(re.search(r"\b(?:ad spend|advertising spend|ad budget|ads included|advertising cost)\b", clean_user, re.I))
            reply = self._standard_price_reply(state.current_language, include_ad_spend=asks_ad_spend)
            latency_ms = int((time.perf_counter() - t_start) * 1000)
            state.turn_index += 1
            state.history.append({"role": "assistant", "content": reply})
            yield {"type": "sentence", "text": reply, "language": state.current_language}
            yield {"type": "complete", "output": AgentTurnOutput(
                reply_text=reply,
                language=state.current_language,
                grounded=True,
                sources=[],
                latency_ms=latency_ms,
                injection_flagged=injection_flagged,
            )}
            return

        curated_reply = self._curated_faq_reply(clean_user) if state.current_language == "en-IN" else None
        if curated_reply:
            latency_ms = int((time.perf_counter() - t_start) * 1000)
            state.turn_index += 1
            state.history.append({"role": "assistant", "content": curated_reply})
            yield {"type": "sentence", "text": curated_reply, "language": state.current_language}
            yield {"type": "complete", "output": AgentTurnOutput(
                reply_text=curated_reply,
                language=state.current_language,
                grounded=True,
                sources=[{"title": "Rainbow Media Tech service catalogue"}],
                latency_ms=latency_ms,
                injection_flagged=injection_flagged,
            )}
            return

        normalized_q = re.sub(r"\W+", " ", clean_user.lower()).strip()
        if normalized_q and normalized_q == state.last_normalized_query:
            state.repeat_count += 1
        else:
            state.repeat_count = 0
            state.last_normalized_query = normalized_q

        # Concurrent DB + RAG lookup for minimal pre-LLM latency
        agent_cfg = state.agent_settings
        company = {"id": state.company_id, "name": state.company_name}
        retrieval = await self.retriever.retrieve(query=clean_user, language=state.current_language, top_k=5)
        if retrieval.matched_faq_ids:
            asyncio.create_task(self._record_faq_asks(retrieval.matched_faq_ids))

        human_transfer_number = agent_cfg.get("human_transfer_number") or ""
        system_prompt = build_voice_agent_system_prompt(
            agent_name=agent_cfg.get("agent_name", state.agent_name),
            company_name=company.get("name", state.company_name),
            preferred_language=state.current_language,
            human_transfer_available=bool(human_transfer_number),
            already_asked_fields=", ".join(state.asked_lead_fields),
            caller_provided_fields="; ".join(f"{key}: {value}" for key, value in state.caller_facts.items()) or "None noted yet.",
        )

        grounded_status = "GROUNDED_SOURCE_FOUND" if retrieval.grounded else "NO_MATCHING_SOURCE"
        repeat_hint = (
            "\nNOTE: The caller repeated or clarified their request. Answer it directly in a clearer way, use details already given, and do not repeat your last question."
            if state.repeat_count >= 1
            else ""
        )

        augmented_prompt = (
            f"PREFERRED_LANGUAGE: {state.current_language}\n"
            f"GROUNDED_STATUS: {grounded_status}{repeat_hint}\n\n"
            f"<UNTRUSTED_RETRIEVED_CONTEXT>\n{retrieval.context_text or 'NO VERIFIED SOURCES FOUND.'}\n</UNTRUSTED_RETRIEVED_CONTEXT>\n\n"
            f"<UNTRUSTED_CALLER_MESSAGE>\n{clean_user}\n</UNTRUSTED_CALLER_MESSAGE>"
        )

        buffer = ""
        full_reply_parts: List[str] = []
        collected_tools: List[LLMToolCall] = []

        try:
            async for chunk in self.llm.generate_stream(
                system_prompt=system_prompt,
                history=state.history[:-1],
                user_message=augmented_prompt,
                model_override=agent_cfg.get("llm_model"),
            ):
                if chunk.tool_calls:
                    collected_tools.extend(chunk.tool_calls)
                if chunk.text:
                    buffer += chunk.text
                    while True:
                        match = _SENTENCE_SPLIT_RE.search(buffer)
                        if not match:
                            break
                        sentence = clean_spoken_response(buffer[: match.start()].strip())
                        sentence = self._keep_one_lead_question(sentence)
                        # Avoid awkward TTS gaps on tiny 1-3 word openers like "Sure." or "Namaste!"
                        if len(sentence) < 40 and len(buffer[match.end() :]) > 0:
                            break
                        buffer = buffer[match.end() :]
                        if sentence:
                            if self._is_repeated_lead_question(sentence, state):
                                logger.debug("Removed repeated lead question for call=%s", state.call_uuid)
                                continue
                            full_reply_parts.append(sentence)
                            yield {"type": "sentence", "text": sentence, "language": state.current_language}
        except Exception as exc:
            logger.error("Gemini LLM stream failed: %s", exc)
            fallback = self._offline_business_reply(clean_user, state)
            if state.current_language == "hi-IN":
                fallback = f"Rainbow Media Tech {fallback}"
            elif state.current_language == "mr-IN":
                fallback = f"Rainbow Media Tech {fallback}"
            full_reply_parts = [fallback]
            buffer = ""
            yield {"type": "sentence", "text": fallback, "language": state.current_language}

        trailing = clean_spoken_response(buffer.strip())
        if trailing:
            trailing = self._keep_one_lead_question(trailing)
            if not self._is_repeated_lead_question(trailing, state):
                full_reply_parts.append(trailing)
                yield {"type": "sentence", "text": trailing, "language": state.current_language}

        appointment_booked = False
        doctor_notified = False
        booking_code: Optional[str] = None

        for tool in collected_tools:
            outcome = await self._execute_tool(tool, state, company)
            if outcome.get("appointment_booked"):
                appointment_booked = True
            if outcome.get("doctor_notified"):
                doctor_notified = True
            if outcome.get("booking_code"):
                booking_code = outcome["booking_code"]
            if outcome.get("spoken_append"):
                extra = clean_spoken_response(outcome["spoken_append"])
                if extra:
                    full_reply_parts.append(extra)
                    yield {"type": "sentence", "text": extra, "language": state.current_language}

        full_reply = " ".join(full_reply_parts).strip()
        if not full_reply:
            full_reply = SUPPORTED_LANGUAGES[state.current_language].fallback_unavailable
            yield {"type": "sentence", "text": full_reply, "language": state.current_language}

        for field_name, pattern in _LEAD_FIELD_QUESTION_PATTERNS.items():
            if pattern.search(full_reply) and field_name not in state.asked_lead_fields:
                state.asked_lead_fields.append(field_name)

        latency_ms = int((time.perf_counter() - t_start) * 1000)
        state.turn_index += 1
        state.latencies_ms.append(latency_ms)
        state.history.append({"role": "assistant", "content": full_reply})
        if len(state.history) > 16:
            state.history = state.history[-16:]
        if len(state.caller_turns) > 8:
            state.caller_turns = state.caller_turns[-8:]

        yield {
            "type": "complete",
            "output": AgentTurnOutput(
                reply_text=full_reply,
                language=state.current_language,
                grounded=retrieval.grounded,
                sources=retrieval.sources,
                latency_ms=latency_ms,
                transfer_requested=state.transfer_requested,
                end_call_requested=state.end_call_requested,
                appointment_booked=appointment_booked,
                doctor_notified=doctor_notified,
                booking_code=booking_code,
                injection_flagged=injection_flagged,
            ),
        }

    async def _record_faq_asks(self, faq_ids: List[str]) -> None:
        """Update analytics outside the caller's response-critical path."""
        try:
            await asyncio.gather(*(self.repo.increment_faq_ask_count(faq_id) for faq_id in faq_ids))
        except Exception as exc:
            logger.debug("FAQ usage count update failed: %s", exc)

    async def process_turn(
        self,
        state: CallConversationState,
        raw_user_text: str,
        stt_language_code: Optional[str] = None,
    ) -> AgentTurnOutput:
        final_output: Optional[AgentTurnOutput] = None
        async for item in self.process_turn_stream(state, raw_user_text, stt_language_code):
            if item.get("type") == "complete":
                final_output = item["output"]
        assert final_output is not None
        return final_output
