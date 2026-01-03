from omnisystem.packages.jarvos.frankenstein_llm import generate_proposal


def test_llm_unavailable_fallback(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:1")
    result = generate_proposal("test intent", tools=[])

    assert result["ok"] is False
    assert result["reason"] == "llm_unavailable"
    assert "proposal" in result
