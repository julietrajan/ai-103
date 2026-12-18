"""Offline tests: python -m unittest test_pii_redaction"""

from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from azure.ai.textanalytics import RecognizePiiEntitiesResult
from azure.core.exceptions import HttpResponseError
from streamlit.testing.v1 import AppTest

from pii_redaction import MAX_TICKET_LENGTH, RedactedTicket, language_endpoint, redact_ticket


class PiiRedactionTests(unittest.TestCase):
    def test_existing_foundry_resource_is_reused(self):
        with patch.dict(
            "os.environ",
            {"FOUNDRY_PROJECT_ENDPOINT": "https://demo.services.ai.azure.com/api/projects/support"},
        ):
            self.assertEqual(language_endpoint(), "https://demo.services.ai.azure.com")
        with patch.dict("os.environ", {"FOUNDRY_PROJECT_ENDPOINT": "http://example.com"}):
            with self.assertRaises(ValueError):
                language_endpoint()

    def invoke(self, result=None, error=None):
        client = MagicMock()
        client.recognize_pii_entities.return_value = [result]
        client.recognize_pii_entities.side_effect = error
        with (
            patch("pii_redaction.language_endpoint", return_value="https://demo.services.ai.azure.com"),
            patch("pii_redaction.AzureCliCredential"),
            patch("pii_redaction.TextAnalyticsClient") as factory,
        ):
            factory.return_value.__enter__.return_value = client
            output = redact_ticket("Contact avery@example.com about the login error.")
        client.recognize_pii_entities.assert_called_once_with(
            documents=["Contact avery@example.com about the login error."],
            language="en",
            disable_service_logs=True,
            logging_enable=False,
        )
        return output

    def result(self, text="Contact ***************** about the login error.", warnings=None):
        return RecognizePiiEntitiesResult(
            id="0",
            entities=[
                SimpleNamespace(category="Email", confidence_score=0.98, text="avery@example.com")
            ],
            redacted_text=text,
            warnings=warnings or [],
        )

    def test_service_redaction_preserves_issue_without_returning_pii_findings(self):
        result = self.invoke(self.result())
        self.assertNotIn("avery@example.com", repr(result))
        self.assertIn("login error", result.redacted_text)
        self.assertEqual(result.findings[0].category, "Email")

    def test_errors_warnings_and_missing_output_block_sharing(self):
        for result in (
            SimpleNamespace(is_error=True),
            self.result(warnings=[SimpleNamespace(code="Warning")]),
            self.result(text=""),
        ):
            with self.subTest(result=result), self.assertRaises(RuntimeError):
                self.invoke(result)
        with self.assertRaises(HttpResponseError):
            self.invoke(error=HttpResponseError("Service unavailable"))

    def test_no_pii_result_is_preserved(self):
        result = self.result(text="The reset link is broken.")
        result.entities = []
        output = self.invoke(result)
        self.assertEqual(output.redacted_text, "The reset link is broken.")
        self.assertEqual(output.findings, ())

    def test_invalid_input_never_calls_azure(self):
        with patch("pii_redaction.TextAnalyticsClient") as factory:
            for text in ("", "  ", "x" * (MAX_TICKET_LENGTH + 1)):
                with self.subTest(length=len(text)), self.assertRaises(ValueError):
                    redact_ticket(text)
            factory.assert_not_called()


class PiiRedactionAppTests(unittest.TestCase):
    def test_editing_ticket_removes_previous_output_and_download(self):
        app = AppTest.from_file("app_pii_redaction.py").run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.get("download_button")), 0)
        with patch(
            "pii_redaction.redact_ticket",
            return_value=RedactedTicket("Contact ***** about the login error.", ()),
        ):
            app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertIn(
            "Contact ***** about the login error.", [block.value for block in app.code]
        )
        self.assertEqual(len(app.get("download_button")), 1)
        app.text_area[0].set_value("A different ticket").run()
        self.assertEqual(len(app.get("download_button")), 0)
        self.assertEqual(len(app.code), 1)

    def test_analysis_failure_has_no_download_or_exception_details(self):
        app = AppTest.from_file("app_pii_redaction.py").run()
        with patch(
            "pii_redaction.redact_ticket",
            side_effect=HttpResponseError("Sensitive request details"),
        ):
            app.button[0].click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(len(app.get("download_button")), 0)
        self.assertIn("Sharing is blocked", app.error[0].value)
        self.assertNotIn("Sensitive request details", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
