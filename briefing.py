"""Situation briefing: rule-based by default, Google Gemini when GEMINI_API_KEY is set."""
import json
import os
import urllib.request


def rule_based(state: dict) -> str:
    flooded = [n["id"] for n in state["nodes"] if n["risk"] == "flooded"]
    active = [d for d in state["dispatches"] if d["status"] == "en_route"]
    stalled = [d["id"] for d in state["dispatches"] if d["status"] == "stalled"]
    free = sum(v["status"] == "available" for v in state["vehicles"])
    parts = [f"Flooded zones: {', '.join(flooded) or 'none'}.",
             f"{len(active)} deliveries en route, {free} vehicles free."]
    if stalled:
        parts.append(f"Holding for a safe route: {', '.join(stalled)}. Consider a boat or air drop.")
    return " ".join(parts)


def generate(state: dict) -> dict:
    fallback = rule_based(state)
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return {"source": "rules", "text": fallback}
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = ("You are an emergency logistics commander. In under 80 words, brief the relief team "
              "on risks and next actions. Facts: " + fallback)
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:  # noqa: S310 (fixed https host)
            data = json.load(resp)
        return {"source": "gemini", "text": data["candidates"][0]["content"]["parts"][0]["text"].strip()}
    except Exception:  # never let the AI layer break operations
        return {"source": "rules", "text": fallback}
