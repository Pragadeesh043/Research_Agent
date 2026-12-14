"""Local Ollama models with optional fallback and bounded requests."""
import os
from langchain_ollama import ChatOllama
from utils.workflow_runtime import MODEL_CALLS


class LocalModelFallback:
    def __init__(self, primary, fallback=None, *, structured=False, primary_info=None, fallback_info=None):
        self.primary = primary
        self.fallback = fallback
        self.structured = structured
        self.primary_info = primary_info or (primary.model, primary.num_ctx)
        self.fallback_info = fallback_info or ((fallback.model, fallback.num_ctx) if fallback else None)

    def invoke(self, *args, **kwargs):
        def invoke_one(model, info):
            raw = None
            try:
                result = model.invoke(*args, **kwargs)
                raw = result['raw'] if self.structured else result
                if self.structured and result.get('parsing_error'):
                    raise result['parsing_error']
                return result['parsed'] if self.structured else result
            finally:
                calls = MODEL_CALLS.get()
                if calls is not None:
                    usage = getattr(raw, 'usage_metadata', None) or {}
                    metadata = getattr(raw, 'response_metadata', None) or {}
                    calls.append({'model': metadata.get('model') or metadata.get('model_name') or info[0],
                                  'capacity': info[1],
                                  'input': usage.get('input_tokens', metadata.get('prompt_eval_count')),
                                  'output': usage.get('output_tokens', metadata.get('eval_count'))})
        try:
            return invoke_one(self.primary, self.primary_info)
        except Exception as exc:
            if self.fallback is None:
                raise
            print(f"[MODEL] Primary failed ({type(exc).__name__}); using local fallback.", flush=True)
            return invoke_one(self.fallback, self.fallback_info)

    def bind_tools(self, tools):
        return LocalModelFallback(self.primary.bind_tools(tools),
                                  self.fallback.bind_tools(tools) if self.fallback else None,
                                  primary_info=self.primary_info, fallback_info=self.fallback_info)

    def with_structured_output(self, schema):
        return LocalModelFallback(self.primary.with_structured_output(schema, include_raw=True),
                                  self.fallback.with_structured_output(schema, include_raw=True) if self.fallback else None,
                                  structured=True, primary_info=self.primary_info, fallback_info=self.fallback_info)

    def bind(self, **kwargs):
        return LocalModelFallback(self.primary.bind(**kwargs),
                                  self.fallback.bind(**kwargs) if self.fallback else None,
                                  structured=self.structured, primary_info=self.primary_info, fallback_info=self.fallback_info)


<<<<<<< HEAD
def make_model(temperature: float, use_secondary: bool = False):
    primary_name = os.getenv('OLLAMA_MODEL', 'qwen3.5:4b')
    secondary_name = os.getenv('OLLAMA_SECONDARY_MODEL', '')
    timeout = float(os.getenv('OLLAMA_REQUEST_TIMEOUT', '120'))
    options = dict(temperature=temperature, num_ctx=8192, num_predict=4096,reasoning=False,
=======
def make_model(temperature: float, *, output_limit: int, use_secondary: bool = False):
    primary_name = os.getenv('OLLAMA_MODEL', 'qwen3.5:4b')
    secondary_name = os.getenv('OLLAMA_SECONDARY_MODEL', '')
    timeout = float(os.getenv('OLLAMA_REQUEST_TIMEOUT', '120'))
    options = dict(temperature=temperature, num_ctx=8192, num_predict=output_limit, reasoning=False,
>>>>>>> master
                   client_kwargs={'timeout': timeout})
    primary = ChatOllama(model=primary_name, **options)
    if use_secondary and secondary_name and secondary_name != primary_name:
        secondary = ChatOllama(model=secondary_name, **options)
        return LocalModelFallback(secondary, primary)
    return LocalModelFallback(primary)


<<<<<<< HEAD
reasoning_model = make_model(0)
writing_model = make_model(0.4, use_secondary=False)
=======
planner_model = make_model(0, output_limit=512)
researcher_model = make_model(0, output_limit=1536)
supervisor_model = make_model(0, output_limit=512)
reviewer_model = make_model(0, output_limit=256)
writing_model = make_model(0.4, output_limit=2048)
>>>>>>> master
