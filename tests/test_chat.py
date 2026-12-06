import json
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.schemas.chat import split_user_history
from backend.app.services.agents.chat import ChatAgent, UNAVAILABLE_REPLY
from backend.app.services.agents.hf_space_client import call_hf_chatbot, get_hf_client


def dialogue(topic, followup="Cho em thêm ví dụ"):
    return [
        {"role": "user", "content": topic},
        {"role": "assistant", "content": "Giải thích chủ đề."},
        {"role": "user", "content": followup},
    ]


class ChatHistoryTests(unittest.TestCase):
    def test_split_preserves_previous_identical_user_message(self):
        messages = [{"role": "system", "content": "Tutor"}, *dialogue("Ví dụ?", "Ví dụ?")]
        self.assertEqual(split_user_history(messages), ("Ví dụ?", messages[1:-1]))

    def test_stream_routes_identical_followups_with_different_history(self):
        agent = ChatAgent()
        topics = ("Giải thích IPA", "Giải thích hiện tại hoàn thành")
        with (
            patch("backend.app.main.init_db"),
            TestClient(app) as client,
            patch.dict("os.environ", {"CHAT_PROVIDER": "hf_space"}),
            patch("backend.app.api.routes.chat.get_chat_agent", return_value=agent),
            patch("backend.app.api.routes.chat.background_save_chat_log") as save_log,
            patch.object(agent, "_call_hf_space", side_effect=lambda _, history, *args: history[0]["content"]) as hf,
        ):
            for topic in topics:
                response = client.post("/api/v1/chat/stream", json={"messages": dialogue(topic)})
                self.assertEqual(response.status_code, 200)
                event = json.loads(response.text.splitlines()[0].removeprefix("data: "))
                self.assertEqual(event["content"], topic)
                self.assertEqual(event["provider"], "hf_space")
                self.assertTrue(response.text.endswith("data: [DONE]\n\n"))
        self.assertEqual(hf.call_count, 2)
        self.assertEqual([call.kwargs["bot_response"] for call in save_log.call_args_list], list(topics))

    def test_faq_only_shortcuts_first_turn(self):
        agent = ChatAgent()
        with (
            patch.dict("os.environ", {"CHAT_PROVIDER": "hf_space"}),
            patch.object(agent, "_call_hf_space", return_value="Hi là một lời chào.") as hf,
        ):
            faq = agent.generate_response([{"role": "user", "content": "Hi!"}])
            self.assertIn("Gia sư", faq)
            self.assertEqual(agent.generate_response(dialogue("Lời chào tiếng Anh", "Hi!")), "Hi là một lời chào.")
        self.assertEqual(hf.call_count, 1)

    def test_gemini_fallback_keeps_roles_and_reports_provider(self):
        model = Mock(model_name="gemini-2.5-flash")
        model.stream_response.return_value = iter(["Ví dụ đúng"])
        agent = ChatAgent()
        report = Mock()
        with (
            patch.dict("os.environ", {"CHAT_PROVIDER": "hf_space"}),
            patch.object(agent, "_call_hf_space", side_effect=RuntimeError("No history endpoint")),
            patch("backend.app.services.agents.base.Agent", return_value=model),
        ):
            result = "".join(agent.stream_response(dialogue("IPA"), on_provider=report))
        self.assertEqual(result, "Ví dụ đúng")
        report.assert_called_once_with("gemini", "gemini-2.5-flash")
        contents = model.stream_response.call_args.args[0]
        self.assertEqual([(turn.role, turn.parts[0].text) for turn in contents], [
            ("user", "IPA"), ("model", "Giải thích chủ đề."), ("user", "Cho em thêm ví dụ"),
        ])
        self.assertEqual(model.stream_response.call_args.kwargs["config"].thinking_config.thinking_budget, 0)

    def test_partial_gemini_stream_is_marked_unavailable(self):
        def failing_stream():
            yield "Partial"
            raise RuntimeError("Interrupted")

        model = Mock(model_name="gemini-2.5-flash")
        model.stream_response.return_value = failing_stream()
        report = Mock()
        with (
            patch.dict("os.environ", {"CHAT_PROVIDER": "gemini"}),
            patch("backend.app.services.agents.base.Agent", return_value=model),
        ):
            chunks = list(ChatAgent().stream_response(dialogue("IPA"), on_provider=report))
        self.assertEqual(chunks, ["Partial", UNAVAILABLE_REPLY])
        report.assert_called_with("unavailable", None)


class ChatPronunciationTests(unittest.TestCase):
    def test_articulation_answers_include_tongue_position_and_voicing(self):
        agent = ChatAgent()
        questions = (
            ("Khẩu hình khi phát âm âm /θ/ thế nào?", ("đầu lưỡi", "răng", "Không rung", "**think**")),
            ("Khẩu hình âm th", ("**/θ/**", "**/ð/**", "**this**")),
            ("Phân biệt cách phát âm /iː/ và /ɪ/", ("**/iː/**", "**/ɪ/**", "**see**", "**ship**")),
        )
        with patch.object(agent, "_call_hf_space") as model:
            for question, expected in questions:
                with self.subTest(question=question):
                    reply = agent.generate_response([{"role": "user", "content": question}])
                    for fragment in expected:
                        self.assertIn(fragment, reply)
        model.assert_not_called()

    def test_articulation_for_a_word_and_a_follow_up_uses_its_spoken_sounds(self):
        agent = ChatAgent()
        for messages in (
            [{"role": "user", "content": "Khẩu hình khi đọc debt"}],
            dialogue("Từ debt phát âm thế nào?", "Khẩu hình thì sao?"),
        ):
            with self.subTest(messages=messages):
                reply = agent.generate_response(messages)
                self.assertIn("**IPA:** /dɛt/", reply)
                self.assertIn("**Khẩu hình theo từng âm**", reply)
                self.assertIn("**/d/**", reply)
                self.assertIn("**/ɛ/**", reply)
                self.assertIn("**/t/**", reply)
                self.assertNotIn("**/b/**", reply)

    def test_routes_use_a_fixed_dictionary_answer_for_debt(self):
        agent = ChatAgent()
        question = [{"role": "user", "content": "Từ ‘debt’ có đọc chữ b không? Cho IPA."}]
        self.assertIn("**IPA:** /dɛt/", agent.generate_response(question))
        with (
            patch("backend.app.main.init_db"),
            TestClient(app) as client,
            patch("backend.app.api.routes.chat.get_chat_agent", return_value=agent),
            patch("backend.app.api.routes.chat.background_save_chat_log"),
            patch.object(agent, "_call_hf_space") as model,
        ):
            streamed = client.post("/api/v1/chat/stream", json={"messages": question})
            rest = client.post("/api/v1/chat-bot", json={"messages": question})
        event = json.loads(streamed.text.splitlines()[0].removeprefix("data: "))
        self.assertEqual(event["provider"], "dictionary")
        self.assertEqual(event["model"], "CMUdict")
        self.assertEqual(event["content"], rest.json()["reply"])
        self.assertIn("**IPA:** /dɛt/", event["content"])
        self.assertIn("Không phát âm chữ **b**", event["content"])
        self.assertTrue(streamed.text.endswith("data: [DONE]\n\n"))
        model.assert_not_called()

    def test_uses_the_previous_lookup_for_a_follow_up_example(self):
        agent = ChatAgent()
        report = Mock()
        reply = "".join(agent.stream_response(
            dialogue("Phát âm từ debt", "Cho em thêm ví dụ"), on_provider=report
        ))
        self.assertIn("She paid off her **debt**.", reply)
        report.assert_called_once_with("dictionary", "CMUdict")

    def test_reports_stress_multiple_readings_and_unknown_words(self):
        agent = ChatAgent()
        for question, expected in (
            ("Trọng âm của banana ở đâu?", ("Âm tiết 2.",)),
            ("Hướng dẫn cho tôi từ read", ("/ɹid/", "/ɹɛd/", "quá khứ")),
            ("IPA của splornx", ("Chưa tìm thấy", "**splornx**")),
        ):
            with self.subTest(question=question):
                reply = agent.generate_response([{"role": "user", "content": question}])
                for phrase in expected:
                    self.assertIn(phrase, reply)


class ChatFailureTests(unittest.TestCase):
    def test_interrupted_stream_emits_failure_without_logging_partial_reply(self):
        def failing_stream(messages, *, on_provider):
            on_provider("gemini", "test-model")
            yield "Partial"
            on_provider("unavailable", None)
            yield UNAVAILABLE_REPLY

        with (
            patch("backend.app.main.init_db"),
            TestClient(app) as client,
            patch("backend.app.api.routes.chat.get_chat_agent") as get_agent,
            patch("backend.app.api.routes.chat.background_save_chat_log") as save_log,
        ):
            get_agent.return_value.stream_response.side_effect = failing_stream
            response = client.post("/api/v1/chat/stream", json={"messages": dialogue("IPA")})

        self.assertEqual(response.status_code, 200)
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        self.assertEqual(events[0]["content"], "Partial")
        self.assertEqual(events[1], {"error": UNAVAILABLE_REPLY, "provider": "unavailable", "model": None})
        save_log.assert_not_called()

    def test_rest_failure_returns_503_without_logging_unavailable_reply(self):
        with (
            patch("backend.app.main.init_db"),
            TestClient(app) as client,
            patch("backend.app.api.routes.chat.get_chat_agent") as get_agent,
            patch("backend.app.api.routes.chat.background_save_chat_log") as save_log,
        ):
            get_agent.return_value.generate_response.return_value = UNAVAILABLE_REPLY
            response = client.post("/api/v1/chat-bot", json={"messages": dialogue("IPA")})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], UNAVAILABLE_REPLY)
        save_log.assert_not_called()


class HFChatClientTests(unittest.TestCase):
    def client_with_endpoint(self, endpoint, result="Answer"):
        client = Mock()
        client.view_api.return_value = {"named_endpoints": {endpoint: {}}}
        client.submit.return_value.result.return_value = result
        return client

    def test_passes_explicit_history(self):
        client = self.client_with_endpoint("/chat_with_history")
        message, history = split_user_history(dialogue("IPA"))
        self.assertEqual(call_hf_chatbot(message, history, client=client), "Answer")
        self.assertEqual(client.submit.call_args.kwargs["history"], history)
        self.assertEqual(client.submit.call_args.kwargs["api_name"], "/chat_with_history")

    def test_direct_gradio_url_disables_hugging_face_credentials(self):
        with patch("backend.app.services.agents.hf_space_client.Client") as client:
            get_hf_client("http://127.0.0.1:7860", force_reload=True)
        self.assertIs(client.call_args.kwargs["token"], False)

    def test_does_not_send_followup_to_implicit_history_endpoint(self):
        client = self.client_with_endpoint("/respond")
        with self.assertRaisesRegex(RuntimeError, "/chat_with_history"):
            call_hf_chatbot("Follow-up", dialogue("IPA"), client=client)
        client.submit.assert_not_called()

    def test_legacy_first_turn_uses_a_fresh_gradio_session(self):
        shared = self.client_with_endpoint("/respond")
        isolated = self.client_with_endpoint("/respond", ("Reply", None))
        with patch("backend.app.services.agents.hf_space_client.get_hf_client", side_effect=[shared, isolated]) as connect:
            self.assertEqual(call_hf_chatbot("Question"), "Reply")
        shared.submit.assert_not_called()
        self.assertTrue(connect.call_args.kwargs["force_reload"])
        isolated.close.assert_called_once()

    def test_cancels_timed_out_job_and_rejects_space_error_text(self):
        client = self.client_with_endpoint("/chat_with_history", "⚠️ Lỗi xử lý")
        with self.assertRaisesRegex(RuntimeError, "no usable answer"):
            call_hf_chatbot("Question", client=client)
        job = client.submit.return_value
        job.result.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            call_hf_chatbot("Question", client=client)
        job.cancel.assert_called_once()
