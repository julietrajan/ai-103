"""Offline UI regression tests: python -m unittest test_learn_mcp"""

import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from app_learn_mcp import EXAMPLES


def render_app():
    from app_learn_mcp import main
    main()


class LearnMCPTests(unittest.TestCase):
    def setUp(self):
        self.discovery = {
            "server": {"name": "Test Learn server"},
            "tools": [
                {"name": name, "description": name, "inputSchema": {"type": "object"}}
                for name in EXAMPLES
            ],
        }
        self.response = {"isError": False, "content": [{"type": "text", "text": "Test result"}]}
        self.patcher = patch("app_learn_mcp.run_exchange", side_effect=self.exchange)
        self.remote = self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def exchange(self, name=None, arguments=None):
        return self.discovery if name is None else self.response

    def test_each_tool_submits_its_example_and_displays_result(self):
        app = AppTest.from_function(render_app).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[0].value, "3")
        for name, arguments in EXAMPLES.items():
            with self.subTest(tool=name):
                app.selectbox[0].select(name).run()
                next(button for button in app.button if button.label == "Call remote tool").click().run()
                self.assertFalse(app.exception)
                self.assertFalse(app.error)
                self.remote.assert_called_with(name, arguments)
                self.assertEqual(app.session_state["learn_result"]["response"], self.response)

    def test_invalid_json_and_non_object_are_not_sent(self):
        app = AppTest.from_function(render_app).run()
        for value, message in [("{", "Invalid JSON"), ("[]", "must be a JSON object")]:
            with self.subTest(value=value):
                app.text_area[0].set_value(value)
                next(button for button in app.button if button.label == "Call remote tool").click().run()
                self.assertIn(message, app.error[0].value)
        self.assertEqual(self.remote.call_count, 1)

    def test_remote_failure_clears_previous_result(self):
        app = AppTest.from_function(render_app).run()
        submit = lambda: next(button for button in app.button if button.label == "Call remote tool")
        submit().click().run()
        self.assertIn("learn_result", app.session_state)
        self.remote.side_effect = TimeoutError("Remote server timed out")
        submit().click().run()
        self.assertIn("Remote tool call failed", app.error[0].value)
        self.assertEqual(app.exception[0].message, "Remote server timed out")
        self.assertNotIn("learn_result", app.session_state)


if __name__ == "__main__":
    unittest.main()
