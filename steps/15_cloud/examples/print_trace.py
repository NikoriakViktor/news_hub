"""Приймач трасувань для досліду: слухає OTLP і друкує кожен запит деревом. Замість Jaeger, без Docker.

    python examples/print_trace.py                      # у першому терміналі, порт 4318
    FASTAPI_OTEL_AUTO_CONFIGURE=true OTEL_SERVICE_NAME=news-hub OTEL_METRICS_EXPORTER=none \\
      OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 … python examples/streams_server.py    # у другому
"""
import gzip
import os
import sys
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

sys.stdout.reconfigure(line_buffering=True)                    # type: ignore[union-attr]
SHOW = ("db.query.text", "gen_ai.request.model", "url.query")
FULL = os.getenv("FULL") == "1"                                # FULL=1 — усі атрибути відрізків
waiting: dict[bytes, dict[bytes, list[Any]]] = defaultdict(lambda: defaultdict(list))


def show(span: Any, tree: dict[bytes, list[Any]], start: int, depth: int) -> None:
    at, took = (span.start_time_unix_nano - start) / 1e6, (span.end_time_unix_nano - span.start_time_unix_nano) / 1e6
    values = {a.key: a.value.string_value or a.value.int_value for a in span.attributes}
    note = "  ".join(" ".join(str(values[key]).split())[:60] for key in SHOW if key in values)
    failed = f"  ✗ {span.status.message}" if span.status.code == 2 else ""
    print(f"{'  ' * depth + span.name:<34} +{at:7.1f} мс {took:9.1f} мс{failed}  {note}".rstrip())
    if FULL:
        for key, value in values.items():
            print(f"{'  ' * depth}    {key} = {value}")
        for log in span.events:
            print(f"{'  ' * depth}    подія {log.name}: {[a.value.string_value[:80] for a in log.attributes]}")
    for child in sorted(tree[span.span_id], key=lambda s: s.start_time_unix_nano):
        show(child, tree, start, depth + 1)


class Collector(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        if self.path != "/v1/traces":
            return
        if self.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
        for resource in ExportTraceServiceRequest.FromString(body).resource_spans:
            for scope in resource.scope_spans:
                for span in scope.spans:
                    waiting[span.trace_id][span.parent_span_id].append(span)
        for trace_id in [key for key, tree in waiting.items() if tree.get(b"")]:      # корінь закінчується останнім
            tree = waiting.pop(trace_id)
            root = tree[b""][0]
            print(f"\ntrace={trace_id.hex()}")
            show(root, tree, root.start_time_unix_nano, 0)

    def log_message(self, *_args: object) -> None:
        pass


if __name__ == "__main__":
    port = int(os.getenv("OTLP_PORT", "4318"))
    print(f"чекаю трасування на http://localhost:{port}/v1/traces")
    HTTPServer(("127.0.0.1", port), Collector).serve_forever()
