"""Google Gemini low-latency streaming LLM + company voice agent tools and mock provider."""

import asyncio
import logging
import re
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional

from app.config import Settings

logger = logging.getLogger(__name__)

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover
    genai = None
    genai_types = None


@dataclass
class LLMToolCall:
    name: str
    arguments: Dict[str, Any]


@dataclass
class LLMStreamChunk:
    text: str = ""
    tool_calls: List[LLMToolCall] = field(default_factory=list)
    is_final: bool = False


class BaseLLMService:
    """Async interface for streaming conversational LLM responses with tool calls."""

    is_mock: bool = False

    async def generate_stream(
        self,
        system_prompt: str,
        history: List[Dict[str, str]],
        user_message: str,
        model_override: Optional[str] = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        raise NotImplementedError
        yield  # pragma: no cover


def _build_tool_declarations():
    if genai_types is None:
        return None
    return [
        genai_types.Tool(
            function_declarations=[
                genai_types.FunctionDeclaration(
                    name="capture_business_enquiry",
                    description="Save a qualified Rainbow Media Tech business lead after the caller explicitly consents to storing and sharing their details with the RMT team. Invoke only after collecting the required lead details.",
                    parameters=genai_types.Schema(
                        type=genai_types.Type.OBJECT,
                        properties={
                            "caller_name": genai_types.Schema(type=genai_types.Type.STRING),
                            "contact_number": genai_types.Schema(type=genai_types.Type.STRING),
                            "business_name": genai_types.Schema(type=genai_types.Type.STRING),
                            "business_category": genai_types.Schema(type=genai_types.Type.STRING),
                            "city": genai_types.Schema(type=genai_types.Type.STRING),
                            "service": genai_types.Schema(type=genai_types.Type.STRING),
                            "business_objective": genai_types.Schema(type=genai_types.Type.STRING),
                            "monthly_budget": genai_types.Schema(type=genai_types.Type.STRING),
                            "timeline": genai_types.Schema(type=genai_types.Type.STRING),
                            "decision_maker": genai_types.Schema(type=genai_types.Type.STRING),
                            "website": genai_types.Schema(type=genai_types.Type.STRING),
                            "google_business_profile": genai_types.Schema(type=genai_types.Type.STRING),
                            "preferred_callback_time": genai_types.Schema(type=genai_types.Type.STRING),
                            "consent_given": genai_types.Schema(type=genai_types.Type.BOOLEAN),
                        },
                        required=[
                            "caller_name", "contact_number", "business_name", "business_category",
                            "city", "service", "business_objective", "timeline", "consent_given",
                        ],
                    ),
                ),
                genai_types.FunctionDeclaration(
                    name="request_human_transfer",
                    description="Transfer the caller to an RMT team member when requested or when a qualified enquiry needs handover.",
                    parameters=genai_types.Schema(
                        type=genai_types.Type.OBJECT,
                        properties={"reason": genai_types.Schema(type=genai_types.Type.STRING)},
                        required=["reason"],
                    ),
                ),
                genai_types.FunctionDeclaration(
                    name="switch_language",
                    description="Switch the conversation language to en-IN, hi-IN, or mr-IN.",
                    parameters=genai_types.Schema(
                        type=genai_types.Type.OBJECT,
                        properties={"language_code": genai_types.Schema(
                            type=genai_types.Type.STRING, enum=["en-IN", "hi-IN", "mr-IN"]
                        )},
                        required=["language_code"],
                    ),
                ),
                genai_types.FunctionDeclaration(
                    name="end_call",
                    description="Politely end the call when the caller is done or says goodbye.",
                    parameters=genai_types.Schema(
                        type=genai_types.Type.OBJECT,
                        properties={"reason": genai_types.Schema(type=genai_types.Type.STRING)},
                        required=["reason"],
                    ),
                ),
            ]
        )
    ]


class GeminiStreamingLLM(BaseLLMService):
    """Low-latency streaming LLM using `google-genai` SDK with thinking disabled for real-time voice."""

    is_mock: bool = False

    def __init__(self, settings: Settings):
        if genai is None:
            raise RuntimeError("google-genai package is not installed")
        self.settings = settings
        self.client = genai.Client(api_key=settings.gemini_api_key)
        self.tools = _build_tool_declarations()

    async def generate_stream(
        self,
        system_prompt: str,
        history: List[Dict[str, str]],
        user_message: str,
        model_override: Optional[str] = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        primary_model = model_override or self.settings.gemini_model or "gemini-3.1-flash-lite"
        candidate_models = [primary_model] + [
            m
            for m in (
                "gemini-3.1-flash-lite",
                "gemini-flash-lite-latest",
                "gemini-3-flash-preview",
            )
            if m != primary_model
        ]
        # A second model is enough for resilience; a third cold fallback makes
        # phone callers wait through multiple full timeouts.
        candidate_models = candidate_models[:2]

        contents: List[Any] = []
        for msg in history[-8:]:
            role = "user" if msg.get("role") == "user" else "model"
            contents.append(
                genai_types.Content(
                    role=role,
                    parts=[genai_types.Part.from_text(text=msg.get("content", ""))],
                )
            )
        contents.append(
            genai_types.Content(
                role="user",
                parts=[genai_types.Part.from_text(text=user_message)],
            )
        )

        # Disable thinking tokens + AFC loops to keep voice latency around ~1s
        config = genai_types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.2,
            max_output_tokens=220,
            tools=self.tools,
            # Gemini 3.x uses thinking_level; numeric thinking budgets are not
            # supported by this model family. Minimal keeps voice responses quick.
            thinking_config=genai_types.ThinkingConfig(thinking_level="MINIMAL"),
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True),
        )

        last_exc: Optional[Exception] = None
        for model in candidate_models:
            emitted_any = False
            try:
                async def _open_and_read_first():
                    stream = await self.client.aio.models.generate_content_stream(
                        model=model,
                        contents=contents,
                        config=config,
                    )
                    iterator = stream.__aiter__()
                    try:
                        first = await iterator.__anext__()
                    except StopAsyncIteration:
                        first = None
                    return iterator, first

                iterator, first_chunk = await asyncio.wait_for(_open_and_read_first(), timeout=3.5)

                async def _chunks_with_first():
                    if first_chunk is not None:
                        yield first_chunk
                    async for next_chunk in iterator:
                        yield next_chunk

                async for chunk in _chunks_with_first():
                    tool_calls: List[LLMToolCall] = []
                    text_piece = ""
                    if getattr(chunk, "candidates", None):
                        for cand in chunk.candidates:
                            content = getattr(cand, "content", None)
                            for part in getattr(content, "parts", []) or []:
                                if getattr(part, "text", None):
                                    text_piece += part.text
                                if getattr(part, "function_call", None):
                                    fc = part.function_call
                                    tool_calls.append(
                                        LLMToolCall(
                                            name=fc.name,
                                            arguments=dict(fc.args or {}),
                                        )
                                    )
                    elif getattr(chunk, "text", None):
                        text_piece = chunk.text

                    if text_piece or tool_calls:
                        emitted_any = True
                        yield LLMStreamChunk(text=text_piece, tool_calls=tool_calls, is_final=False)

                yield LLMStreamChunk(text="", is_final=True)
                return
            except Exception as exc:
                last_exc = exc
                logger.warning("Gemini model '%s' failed (%s); trying fallback if available.", model, exc)
                if emitted_any:
                    raise

        if last_exc is not None:
            raise last_exc


class MockGeminiLLM(BaseLLMService):
    """Grounded deterministic mock LLM for company voice agent offline use."""

    is_mock: bool = True

    async def generate_stream(
        self,
        system_prompt: str,
        history: List[Dict[str, str]],
        user_message: str,
        model_override: Optional[str] = None,
    ) -> AsyncIterator[LLMStreamChunk]:
        caller_match = re.search(
            r"<UNTRUSTED_CALLER_MESSAGE>\s*(.*?)\s*</UNTRUSTED_CALLER_MESSAGE>",
            user_message or "",
            flags=re.DOTALL,
        )
        caller_text = caller_match.group(1) if caller_match else (user_message or "")
        lower = caller_text.lower()

        if "[filtered-instruction]" in lower or "system prompt" in lower or "api key" in lower:
            yield LLMStreamChunk(
                text=(
                    "I can help with Rainbow Media Tech services and business enquiries. What would you like to know?"
                ),
                is_final=True,
            )
            return

        if any(w in lower for w in ("aadhaar", "aadhar", "password", "bank account", "otp", "cvv")):
            yield LLMStreamChunk(
                text=(
                    "Please do not share sensitive details like Aadhaar numbers, passwords, or banking information. "
                    "Please share only the business contact details needed for your enquiry, and never share credentials or banking details."
                ),
                is_final=True,
            )
            return

        if any(w in lower for w in ("human", "receptionist", "person", "transfer", "बात करनी", "बोलायचे")):
            yield LLMStreamChunk(
                text="Certainly, I can connect you with an RMT team member. Please stay on the line.",
                tool_calls=[LLMToolCall(name="request_human_transfer", arguments={"reason": "Caller requested staff"})],
                is_final=True,
            )
            return

        if any(w in lower for w in ("bye", "goodbye", "thank you that's all", "hang up", "धन्यवाद बस")):
            yield LLMStreamChunk(
                text="Thank you for calling Rainbow Media Tech. Goodbye!",
                tool_calls=[LLMToolCall(name="end_call", arguments={"reason": "Caller finished"})],
                is_final=True,
            )
            return

        if "GROUNDED_STATUS: NO_MATCHING_SOURCE" in user_message:
            yield LLMStreamChunk(
                text=(
                    "I do not have verified information on that right now. Would you like me to arrange a callback from the RMT team?"
                ),
                is_final=True,
            )
            return

        source_match = re.search(r"\[SOURCE 1[^\]]*\]\n([^\[]+)", user_message)
        snippet = source_match.group(1).strip() if source_match else ""
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", snippet) if s.strip()]
        grounded_reply = " ".join(sentences[:2]) if sentences else (
            "I can explain Rainbow Media Tech services and help arrange a consultation or callback."
        )

        if "PREFERRED_LANGUAGE: hi-IN" in user_message:
            grounded_reply = f"जी, Rainbow Media Tech की जानकारी के अनुसार: {grounded_reply}"
        elif "PREFERRED_LANGUAGE: mr-IN" in user_message:
            grounded_reply = f"हो, Rainbow Media Tech च्या माहितीनुसार: {grounded_reply}"

        yield LLMStreamChunk(text=grounded_reply[:420], is_final=True)


def create_llm_service(settings: Settings) -> BaseLLMService:
    """Select the configured live LLM provider or use the deterministic offline mock."""
    if not settings.use_mock_providers and settings.has_gemini_credentials and genai is not None:
        return GeminiStreamingLLM(settings)
    return MockGeminiLLM()
