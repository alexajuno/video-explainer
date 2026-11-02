"""The voice: OpenAI text to speech, one call per narration line.

gpt-4o-mini-tts takes instructions on how to speak, which tts-1 (the demo's voice) does not; it
answered a test line in about 2 s on 2026-11-02. The key is OPENAI_API_KEY, or the user's
`pass dev/openai-personal-api-key` when that is unset.
"""

import os
import subprocess
from pathlib import Path

import httpx

OPENAI_URL = "https://api.openai.com/v1"
MODEL = os.environ.get("EXPLAINER_VOICE_MODEL", "gpt-4o-mini-tts")
VOICE = os.environ.get("EXPLAINER_VOICE", "coral")
HOW = (
    "A calm, friendly teacher explaining to a curious beginner. Natural pace, warm, "
    "a small pause before each new idea. Read symbols the way a person would say them."
)
TIMEOUT = 30  # seconds for one line
ATTEMPTS = 2


def openai_key() -> str:
    if key := os.environ.get("OPENAI_API_KEY"):
        return key
    try:
        done = subprocess.run(
            ["pass", "dev/openai-personal-api-key"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("the voice needs OPENAI_API_KEY, or pass's openai key") from error
    return done.stdout.splitlines()[0].strip()


class Speaker:
    def __init__(self) -> None:
        self.key = openai_key()

    async def speak(self, line: str, path: Path) -> None:
        """Writes the line, spoken, to `path` as mp3. Tries twice."""
        body = {"model": MODEL, "voice": VOICE, "input": line}
        if MODEL != "tts-1":
            body["instructions"] = HOW
        error = ""
        for _ in range(ATTEMPTS):
            try:
                async with httpx.AsyncClient(base_url=OPENAI_URL, timeout=TIMEOUT) as client:
                    response = await client.post(
                        "/audio/speech",
                        json=body,
                        headers={"Authorization": f"Bearer {self.key}"},
                    )
            except httpx.HTTPError as failure:
                error = f"{type(failure).__name__}: {failure}"
                continue
            if not response.is_error:
                path.write_bytes(response.content)
                return
            error = f"OpenAI answered {response.status_code}: {response.text[:300]}"
        raise RuntimeError(f"no audio for the line after {ATTEMPTS} attempts: {error}")
