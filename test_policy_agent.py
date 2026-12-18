"""Offline tests: python -m unittest test_policy_agent"""

from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from policy_agent import ask_policy, validate_knowledge_base


class PolicyAgentTests(unittest.TestCase):
    def invoke(self, answer, calls):
        project = MagicMock()
        client = project.get_openai_client.return_value.__enter__.return_value
        client.responses.create.return_value = SimpleNamespace(
            status="completed", output_text=answer, output=calls, error=None
        )
        with (
            patch("policy_agent.AzureCliCredential"),
            patch("policy_agent.validate_knowledge_base"),
            patch("policy_agent.project_endpoint", return_value="https://example.test"),
            patch("policy_agent.AIProjectClient") as factory,
        ):
            factory.return_value.__enter__.return_value = project
            return ask_policy("Does the policy cover lounge access?")

    def retrieval(self, error=None):
        call = MagicMock()
        call.type = "mcp_call"
        call.model_dump.return_value = {
            "type": "mcp_call", "name": "knowledge_base_retrieve", "error": error
        }
        return call

    def test_not_found_is_preserved_after_successful_retrieval(self):
        answer, trace = self.invoke("Not Found", [self.retrieval()])
        self.assertEqual(answer, "Not Found")
        self.assertEqual(len(trace), 1)

    def test_missing_retrieval_or_tool_failure_cannot_be_an_answer(self):
        with self.assertRaisesRegex(RuntimeError, "did not retrieve"):
            self.invoke("Not Found", [])
        with self.assertRaisesRegex(RuntimeError, "retrieval failed"):
            self.invoke("Not Found", [self.retrieval({"message": "Access denied"})])

    def test_additional_knowledge_source_is_rejected(self):
        with patch("policy_agent.requests.get") as get:
            get.return_value.json.return_value = {
                "knowledgeSources": [{"name": "ks-file-974"}, {"name": "other"}]
            }
            with self.assertRaisesRegex(ValueError, "must contain only policy source"):
                validate_knowledge_base(MagicMock())


if __name__ == "__main__":
    unittest.main()
