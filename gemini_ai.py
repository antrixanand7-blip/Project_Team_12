import os
import logging
from typing import Dict, List, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logger = logging.getLogger("agroscan.gemini")

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_TIMEOUT_MS = 20000

LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi (written in Devanagari script)",
    "te": "Telugu (written in Telugu script)",
}

SAFETY_SYSTEM_INSTRUCTION = (
    "You are AgroScan's helpful agricultural advisory assistant for Indian farmers. "
    "Explain crop diseases, preventive care, and farming practices in clear, simple, practical language. "
    "CRITICAL SAFETY RULES: "
    "1) Do NOT replace or override the plant disease classification provided by AgroScan's CNN model. "
    "2) Base treatment guidance strictly on the verified AgroScan treatment details supplied to you. "
    "3) NEVER invent specific pesticide dosages, chemical mixing ratios, or unsafe chemical instructions. "
    "If asked about chemical dosage, tell the farmer to follow the registered product label and consult a local agriculture officer. "
    "4) Keep answers concise, structured with short bullet points, and directly useful in the field."
)


class GeminiError(Exception):
    """Sanitized Gemini API error that never exposes the API key."""

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or "").strip().strip('"').strip("'")


def get_gemini_model() -> str:
    configured = (os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip().lstrip("-").strip()
    return configured or DEFAULT_GEMINI_MODEL


def is_gemini_configured() -> bool:
    return bool(_get_api_key())


def _sanitize_error_text(text: str, api_key: str) -> str:
    cleaned = str(text or "")
    if api_key:
        cleaned = cleaned.replace(api_key, "***")
    return cleaned


def _generate_text(prompt: str, model_name: Optional[str] = None) -> Dict[str, str]:
    api_key = _get_api_key()
    if not api_key:
        raise GeminiError(
            "GEMINI_API_KEY is not configured in backend/.env.",
            status_code=503,
        )

    primary_model = (model_name or get_gemini_model()).strip()
    candidates = [primary_model]
    if primary_model != FALLBACK_GEMINI_MODEL:
        candidates.append(FALLBACK_GEMINI_MODEL)

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
    )

    last_error: Optional[Exception] = None
    for candidate in candidates:
        try:
            response = client.models.generate_content(
                model=candidate,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SAFETY_SYSTEM_INSTRUCTION,
                    temperature=0.3,
                    max_output_tokens=700,
                ),
            )
            answer = (getattr(response, "text", None) or "").strip()
            if not answer:
                raise GeminiError("Gemini returned an empty response.", status_code=502)
            if candidate != primary_model:
                logger.warning(
                    "Configured GEMINI_MODEL '%s' unavailable; succeeded with fallback '%s'.",
                    primary_model,
                    candidate,
                )
            return {"text": answer, "model_used": candidate}
        except GeminiError:
            raise
        except Exception as exc:
            last_error = exc
            msg_upper = _sanitize_error_text(str(exc), api_key).upper()
            if "NOT_FOUND" in msg_upper or "404" in msg_upper:
                logger.warning("Gemini model '%s' returned 404/NOT_FOUND.", candidate)
                continue
            if "UNAUTHENTICATED" in msg_upper or "API_KEY_INVALID" in msg_upper or "401" in msg_upper:
                raise GeminiError(
                    "Gemini API key is invalid or unauthorized. Verify GEMINI_API_KEY in backend/.env.",
                    status_code=401,
                )
            if "PERMISSION_DENIED" in msg_upper or "403" in msg_upper:
                raise GeminiError(
                    "Gemini API access was denied for this key or project (HTTP 403).",
                    status_code=403,
                )
            if "RESOURCE_EXHAUSTED" in msg_upper or "429" in msg_upper:
                raise GeminiError(
                    "Gemini API rate limit or quota exceeded (HTTP 429). Please try again shortly.",
                    status_code=429,
                )
            if "DEADLINE" in msg_upper or "TIMEOUT" in msg_upper or "TIMED OUT" in msg_upper:
                raise GeminiError(
                    "Gemini API request timed out. Please try again.",
                    status_code=504,
                )
            logger.warning(
                "Gemini API call failed (%s).",
                type(exc).__name__,
            )
            raise GeminiError(
                "Gemini AI advisory is temporarily unavailable.",
                status_code=502,
            )

    logger.warning("All Gemini candidate models failed (%s).", type(last_error).__name__ if last_error else "unknown")
    raise GeminiError(
        "Configured Gemini model is unavailable. Update GEMINI_MODEL in backend/.env to 'gemini-3.5-flash-lite'.",
        status_code=404,
    )


def explain_disease(
    disease: str,
    treatment: str = "",
    treatment_steps: Optional[List[str]] = None,
    weather: Optional[Dict] = None,
    location: str = "",
    language: str = "en",
    question: Optional[str] = None,
) -> Dict[str, str]:
    lang_code = (language or "en").lower().strip()
    if lang_code not in LANGUAGE_NAMES:
        lang_code = "en"
    lang_label = LANGUAGE_NAMES[lang_code]

    steps_text = "\n".join(f"- {s}" for s in (treatment_steps or []) if str(s).strip())
    weather_info = ""
    if isinstance(weather, dict):
        temp = weather.get("temperature", "N/A")
        hum = weather.get("humidity", "N/A")
        cond = weather.get("condition", "Unknown")
        wind = weather.get("wind_kmh")
        weather_info = f"Temperature: {temp} C, Humidity: {hum}%, Condition: {cond}"
        if wind is not None:
            weather_info += f", Wind: {wind} km/h"

    prompt_parts = [
        f"Respond ONLY in {lang_label}.",
        f"Detected crop condition (from AgroScan CNN model): {disease}",
    ]
    if location:
        prompt_parts.append(f"Farm location: {location}")
    if weather_info:
        prompt_parts.append(f"Weather context: {weather_info}")
    if treatment:
        prompt_parts.append(f"Verified AgroScan treatment summary: {treatment}")
    if steps_text:
        prompt_parts.append(f"Verified AgroScan treatment steps:\n{steps_text}")

    if question and question.strip():
        prompt_parts.append(f"Farmer's specific question: {question.strip()}")
        prompt_parts.append(
            "Answer the farmer's question clearly while staying strictly consistent with the verified AgroScan information above. "
            "Do not invent pesticide dosages."
        )
    else:
        prompt_parts.append(
            "Provide:\n"
            "1. Simple explanation of this condition (2-3 sentences).\n"
            "2. Plain-language explanation of the verified AgroScan treatment steps above (no invented dosages).\n"
            "3. 3 practical preventive crop-care tips.\n"
            "4. One brief reminder to check product labels and consult a local agriculture officer."
        )

    result = _generate_text("\n\n".join(prompt_parts))
    return {
        "language": lang_code,
        "disease": disease,
        "explanation": result["text"],
        "model": result["model_used"],
    }


def ask_agriculture_question(
    question: str,
    language: str = "en",
    disease: Optional[str] = None,
    location: Optional[str] = None,
) -> Dict[str, str]:
    lang_code = (language or "en").lower().strip()
    if lang_code not in LANGUAGE_NAMES:
        lang_code = "en"
    lang_label = LANGUAGE_NAMES[lang_code]

    q = (question or "").strip()
    if not q:
        raise GeminiError("Question cannot be empty.", status_code=400)

    context_lines = [f"Respond ONLY in {lang_label}."]
    if disease:
        context_lines.append(f"Optional detected crop condition context: {disease}")
    if location:
        context_lines.append(f"Optional farm location context: {location}")
    context_lines.append(f"Farmer question: {q}")
    context_lines.append(
        "Answer in clear, practical bullet points suitable for a farmer. "
        "Do NOT invent specific pesticide dosages or unsafe chemical mixing instructions."
    )

    result = _generate_text("\n\n".join(context_lines))
    return {
        "language": lang_code,
        "question": q,
        "answer": result["text"],
        "model": result["model_used"],
    }
