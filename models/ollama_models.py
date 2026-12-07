"""Local Ollama models with optional fallback and bounded requests."""
import os
from langchain_ollama import ChatOllama


class LocalModelFallback:
    def __init__(self, primary, fallback=None):
        self.primary = primary
        self.fallback = fallback

    def invoke(self, *args, **kwargs):
        try:
            return self.primary.invoke(*args, **kwargs)
        except Exception as exc:
            if self.fallback is None:
                raise
            print(f"[MODEL] Primary failed ({type(exc).__name__}); using local fallback.", flush=True)
            return self.fallback.invoke(*args, **kwargs)

    def bind_tools(self, tools):
        return LocalModelFallback(self.primary.bind_tools(tools),
                                  self.fallback.bind_tools(tools) if self.fallback else None)

    def with_structured_output(self, schema):
        return LocalModelFallback(self.primary.with_structured_output(schema),
                                  self.fallback.with_structured_output(schema) if self.fallback else None)

    def bind(self, **kwargs):
        return LocalModelFallback(self.primary.bind(**kwargs),
                                  self.fallback.bind(**kwargs) if self.fallback else None)


def make_model(temperature: float, use_secondary: bool = False):
    primary_name = os.getenv('OLLAMA_MODEL', 'llama3.2:latest')
    secondary_name = os.getenv('OLLAMA_SECONDARY_MODEL', '')
    timeout = float(os.getenv('OLLAMA_REQUEST_TIMEOUT', '120'))
    options = dict(temperature=temperature, num_ctx=16384, num_predict=1000,
                   client_kwargs={'timeout': timeout})
    primary = ChatOllama(model=primary_name, **options)
    if use_secondary and secondary_name and secondary_name != primary_name:
        secondary = ChatOllama(model=secondary_name, **options)
        return LocalModelFallback(secondary, primary)
    return LocalModelFallback(primary)


reasoning_model = make_model(0)
writing_model = make_model(0.4, use_secondary=True)
