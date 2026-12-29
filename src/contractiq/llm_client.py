
import os
from pathlib import Path

from dotenv import load_dotenv
from anthropic import (
    Anthropic,
    AuthenticationError,
    RateLimitError,
    APIConnectionError,
    APIStatusError,
)


# It helps in finding the main ContractIQ project folder
PROJECT_ROOT = Path(__file__).resolve().parents[2]

def create_client() -> Anthropic:
    """Create an authenticated Anthropic API client."""

    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("ANTHROPIC_API_KEY")

    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY was not found in .env")

    return Anthropic(api_key=api_key)



def send_test_message(prompt: str) -> str:
    """Send a prompt to Claude and return its text response."""

    return request_message(prompt, max_tokens=100).content[0].text


def request_message(prompt: str, *, max_tokens: int, system: str | None = None):
    client = create_client()

    try:
        return client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=max_tokens,
            **({"system": system} if system else {}),
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

    except AuthenticationError as error:
        raise RuntimeError("Invalid Anthropic API key.") from error

    except RateLimitError as error:
        raise RuntimeError("Anthropic API rate limit exceeded.") from error

    except APIConnectionError as error:
        raise RuntimeError("Could not connect to Anthropic API.") from error

    except APIStatusError as error:
        raise RuntimeError(
            f"Anthropic API returned status {error.status_code}."
        ) from error

def analyse_contract(text: str) -> str:
    # Helps in checking whether the contract contains text
    if not text.strip():
        raise ValueError("Contract text cannot be empty.")

    # Helps in preparing instructions for analysing the contract
    prompt = (
        "Summarise the following contract in simple English. "
        "Identify the main parties, obligations, and important dates. "
        "Only use information present in the contract. "
        "Do not invent missing details.\n\n"
        f"Contract:\n{text}"
    )

    # Helps in sending the contract text to Claude
    return send_test_message(prompt)
