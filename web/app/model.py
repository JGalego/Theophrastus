"""Stands in for a language model in the tests of the web application.

It answers every question about `average.c` as a good model would. All verdicts still come from the
real engine.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

HARNESS = """void harness(void) {
    INPUT(int, first);
    INPUT(int, second);
    int result = average(first, second);
    int low = first < second ? first : second;
    int high = first < second ? second : first;
    CHECK(low <= result && result <= high, "the result lies between the two readings");
}"""
CORRECTION = """int average(int first, int second) {
    return (int)(((long)first + second) / 2);
}"""
FORMS: dict[str, dict[str, Any]] = {
    "Plan": {
        "understanding": "The program averages two readings.",
        "properties": [
            {
                "title": "The average lies between the readings",
                "statement": "The result is never below both readings or above both.",
                "unit": "average.c:average",
                "concern": "correctness",
                "engine": "cbmc",
                "priority": "high",
                "priority_reason": "A wrong average misleads whoever reads it.",
                "requested": True,
                "quote": "The result lies between them.",
            }
        ],
        "questions": [
            {"question": "May the result be rounded?", "assumption": "Yes, towards zero."}
        ],
        "exclusions": [{"subject": "Speed", "reason": "It is not a property of the code."}],
    },
    "Diagnosis": {
        "explanation": "The sum of two large readings does not fit into an int.",
        "cause": "defect_in_code",
        "advice": "",
    },
    "Review": {"problem": "", "faithful": True},
    "Explanation": {"explanation": "Adds the readings in a wider type."},
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._reply({"data": [{"id": "scripted"}]})

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        form = request.get("response_format")
        if form:
            answer = json.dumps(FORMS[form["json_schema"]["schema"]["title"]])
        else:
            correcting = "found a defect" in request["messages"][-1]["content"]
            answer = f"```c\n{CORRECTION if correcting else HARNESS}\n```"
        self._reply({"choices": [{"message": {"content": answer}}]})

    def _reply(self, body: dict[str, Any]) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


HTTPServer(("127.0.0.1", 8091), Handler).serve_forever()
