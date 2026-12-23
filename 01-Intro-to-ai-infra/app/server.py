import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import Request, urlopen


OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
MODEL_NAME = os.environ.get("MODEL_NAME", "qwen2.5:0.5b")

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Infra Chat</title>
  <style>
    body { font: 16px system-ui, sans-serif; max-width: 720px; margin: 3rem auto; padding: 0 1rem; color: #17212b; }
    h1 { margin-bottom: .25rem; }
    p { color: #53616d; }
    textarea { box-sizing: border-box; width: 100%; min-height: 7rem; padding: .75rem; font: inherit; }
    button { margin-top: .75rem; padding: .6rem 1rem; font: inherit; cursor: pointer; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #f1f5f4; padding: 1rem; min-height: 3rem; }
  </style>
</head>
<body>
  <h1>AI Infra Chat</h1>
  <p>Model: qwen2.5:0.5b, served locally in Kubernetes</p>
  <form id="chat-form">
    <label for="prompt">Prompt</label>
    <textarea id="prompt" required maxlength="2000">Explain what a Kubernetes Service does in one sentence.</textarea>
    <button id="send" type="submit">Send prompt</button>
  </form>
  <h2>Response</h2>
  <pre id="response" aria-live="polite">Ready.</pre>
  <script>
    const form = document.querySelector("#chat-form");
    const button = document.querySelector("#send");
    const output = document.querySelector("#response");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      button.disabled = true;
      output.textContent = "Generating... CPU inference can take a little while.";
      try {
        const result = await fetch("/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: document.querySelector("#prompt").value })
        });
        const data = await result.json();
        if (!result.ok) throw new Error(data.error || "Request failed");
        output.textContent = data.response;
      } catch (error) {
        output.textContent = error.message;
      } finally {
        button.disabled = false;
      }
    });
  </script>
</body>
</html>
"""


class ChatHandler(BaseHTTPRequestHandler):
    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            self.send_json(200, {"status": "ok"})
            return
        if self.path == "/":
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path != "/chat":
            self.send_json(404, {"error": "Not found"})
            return
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length < 1 or content_length > 16384:
                self.send_json(400, {"error": "Request body must be between 1 and 16384 bytes"})
                return
            payload = json.loads(self.rfile.read(content_length))
            prompt = payload.get("prompt", "").strip()
            if not isinstance(prompt, str) or not prompt or len(prompt) > 2000:
                self.send_json(400, {"error": "Prompt must contain 1 to 2000 characters"})
                return
        except (ValueError, AttributeError, TypeError):
            self.send_json(400, {"error": "Send a JSON object with a prompt string"})
            return

        request_body = json.dumps(
            {"model": MODEL_NAME, "prompt": prompt, "stream": False}
        ).encode("utf-8")
        request = Request(
            f"{OLLAMA_URL}/api/generate",
            data=request_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=300) as response:
                result = json.loads(response.read())
            self.send_json(200, {"response": result.get("response", "")})
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            self.send_json(502, {"error": f"Model server request failed: {error}"})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 8080), ChatHandler)
    print("Chat app listening on port 8080", flush=True)
    server.serve_forever()