"""Observable model decisions, not hidden chain-of-thought."""
from langchain_core.callbacks import BaseCallbackHandler
from utils.workflow_runtime import redact


def preview(value, limit=350):
    text = redact(str(value).replace('\n', ' '))
    return text[:limit] + ('…' if len(text) > limit else '')


class TerminalCallbackHandler(BaseCallbackHandler):
    def on_chat_model_start(self, serialized, messages, **kwargs):
        print('[LLM] Thinking / generating response…', flush=True)

    def on_llm_start(self, serialized, prompts, **kwargs):
        print('[LLM] Generating response…', flush=True)

    def on_tool_start(self, serialized, input_str, **kwargs):
        print(f"[TOOL START] {(serialized or {}).get('name', 'tool')}: {preview(input_str)}")

    def on_tool_end(self, output, **kwargs):
        print('[TOOL END]', preview(output))

    def on_tool_error(self, error, **kwargs):
        print('[TOOL ERROR]', preview(error))

    def on_llm_error(self, error, **kwargs):
        print('[LLM ERROR]', preview(error))
