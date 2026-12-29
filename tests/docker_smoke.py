"""Test running REI servers through their published ports. No model downloads."""
import json
import urllib.error
import urllib.request


def check_server(port, *, independent):
    base = f"http://127.0.0.1:{port}"

    def read(path, data=None):
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(base + path, body, {"Content-Type": "application/json", "Origin": base})
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.read() if path == "/" else json.load(response)

    health = read("/health")
    assert health["status"] == "server_up" and health["version"] == "1.3.0", health
    assert bool(health.get("independent_only")) is independent, health
    assert (b'data-independent-only="true"' in read("/").split(b"<head>", 1)[0]) is independent
    if independent:
        assert health["model"] is None and health["ollama_connection"] == "disabled", health
        try:
            read("/api/chat", {"message": "What is 9 + 4?", "mode": "adaptive"})
        except urllib.error.HTTPError as error:
            assert error.code == 400 and "Independent mode only" in json.load(error)["error"]
        else:
            raise AssertionError("The dedicated server accepted a model-backed request")
    else:
        assert health["model"] and health["ollama_connection"] == "unchecked", health

    # Both stacks must work in Independent mode with no Ollama process.
    options = {} if independent else {"mode": "independent"}
    command = "/neural train"
    reply = read("/api/chat", dict(message=command, **options))
    assert reply["audit"]["neural"]["status"] == "trained" and reply["audit"]["model_calls"] == 0
    messages = [dict(role="user", content=command), dict(role="assistant", content=reply["answer"]),
                dict(role="user", content="/neural learn: What number is 12 less than 75?")]
    result = read("/v1/chat/completions", dict(messages=messages, model="rei-local", **options))
    assert "75 - 12 = 63" in result["choices"][0]["message"]["content"]
    assert result["rei_audit"]["model_calls"] == 0 and result["rei_audit"]["mode"] == "independent"
    print(f"Verified UI, health and both APIs on port {port}, independent_only={independent}")


if __name__ == "__main__":
    check_server(7861, independent=False)
    check_server(7863, independent=True)
