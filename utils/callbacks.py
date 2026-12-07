"""Observable model decisions, not hidden chain-of-thought."""
import json
from langchain_core.callbacks import BaseCallbackHandler


def preview(value, limit=350):
    text = str(value).replace('\n', ' ')
    return text[:limit] + ('…' if len(text) > limit else '')


class TerminalCallbackHandler(BaseCallbackHandler):
    def on_chat_model_start(self, serialized, messages, **kwargs):
        print('[LLM] Thinking / generating response…', flush=True)

    def on_llm_start(self, serialized, prompts, **kwargs):
        print('[LLM] Generating response…', flush=True)

    def on_llm_end(self, response, **kwargs):
        for group in response.generations:
            for generation in group:
                message = getattr(generation, 'message', None)
                calls = getattr(message, 'tool_calls', [])
                if calls:
                    for call in calls:
                        print(f"[LLM] Tool decision: {call['name']} {json.dumps(call['args'], ensure_ascii=False)}")
                else:
                    print('[LLM] Text response:', preview(generation.text))

    def on_tool_start(self, serialized, input_str, **kwargs):
        print(f"[TOOL START] {(serialized or {}).get('name', 'tool')}: {input_str}")

    def on_tool_end(self, output, **kwargs):
        print('[TOOL END]', preview(output))

    def on_tool_error(self, error, **kwargs):
        print('[TOOL ERROR]', preview(error))

    def on_llm_error(self, error, **kwargs):
        print('[LLM ERROR]', preview(error))
