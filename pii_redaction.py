"""Redact support tickets with Azure Language on the existing Foundry resource."""

from dataclasses import dataclass
import os
from pathlib import Path
from urllib.parse import urlsplit

from azure.ai.textanalytics import RecognizePiiEntitiesResult, TextAnalyticsClient
from azure.identity import AzureCliCredential
from dotenv import load_dotenv


load_dotenv(Path(__file__).with_name(".env"))

MAX_TICKET_LENGTH = 5120

SAMPLE_TICKET = """Subject: Unable to access my account

Hello, my name is Avery Morgan. I cannot sign in after resetting my password.
My email address is avery.morgan@example.com and my phone number is 202-555-0148.
My mailing address is 123 Main Street, Seattle, WA 98101.
Please help me restore access. The password reset page keeps showing an error."""


@dataclass(frozen=True)
class PiiFinding:
    category: str
    confidence: float


@dataclass(frozen=True)
class RedactedTicket:
    redacted_text: str
    findings: tuple[PiiFinding, ...]


def language_endpoint() -> str:
    """Language uses the resource root, not the Foundry project API path."""
    endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or not parsed.hostname.endswith(
            (".services.ai.azure.com", ".cognitiveservices.azure.com")
        )
        or parsed.username
        or parsed.password
        or parsed.port
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Set FOUNDRY_PROJECT_ENDPOINT to your Azure Foundry HTTPS project endpoint."
        )
    return f"https://{parsed.hostname}"


def redact_ticket(ticket: str) -> RedactedTicket:
    if not ticket.strip():
        raise ValueError("Enter a support ticket before redacting.")
    if len(ticket) > MAX_TICKET_LENGTH:
        raise ValueError(f"Use a ticket of at most {MAX_TICKET_LENGTH:,} characters.")

    endpoint = language_endpoint()
    with AzureCliCredential(process_timeout=60) as credential:
        with TextAnalyticsClient(
            endpoint=endpoint,
            credential=credential,
            logging_enable=False,
            connection_timeout=10,
            read_timeout=30,
        ) as client:
            results = client.recognize_pii_entities(
                documents=[ticket],
                language="en",
                disable_service_logs=True,
                logging_enable=False,
            )

    if len(results) != 1 or not isinstance(results[0], RecognizePiiEntitiesResult):
        raise RuntimeError("Azure Language could not analyze the ticket. Sharing is blocked.")
    result = results[0]
    if result.warnings or not result.redacted_text:
        raise RuntimeError(
            "Azure Language returned warnings or no redacted text. Sharing is blocked."
        )
    return RedactedTicket(
        redacted_text=result.redacted_text,
        findings=tuple(
            PiiFinding(category=entity.category, confidence=entity.confidence_score)
            for entity in result.entities
        ),
    )
