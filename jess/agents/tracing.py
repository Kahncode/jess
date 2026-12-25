"""
Traces of the agents' runs, for a tool such as Logfire or Langfuse (tech §4.7): off unless `tracing.endpoint` is set.

They go to an OpenTelemetry collector of yours: which model, how long, how many tokens, which tools. What was said is
left out unless `tracing.include_content` says otherwise.
"""

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from pydantic_ai import Agent
from pydantic_ai.models.instrumented import InstrumentationSettings

from jess.settings import TracingSettings


def start_tracing(settings: TracingSettings, exporter: SpanExporter | None = None) -> TracerProvider | None:
    """Trace every agent of this process from now on; shut the provider down at its end. None: tracing is off."""
    if settings.endpoint is None:
        return None
    provider = TracerProvider(resource=Resource({"service.name": "jess"}))
    provider.add_span_processor(BatchSpanProcessor(exporter or OTLPSpanExporter(endpoint=str(settings.endpoint))))
    instrumentation = InstrumentationSettings(
        tracer_provider=provider,
        include_content=settings.include_content,
        include_binary_content=False,
        include_model_request_parameters=False,
    )
    Agent.instrument_all(instrumentation)
    return provider


def stop_tracing(provider: TracerProvider | None) -> None:
    if provider is not None:
        Agent.instrument_all(False)  # noqa: FBT003 - the library's own
        provider.shutdown()
