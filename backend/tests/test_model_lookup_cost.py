from app.services import model_registry


def test_single_model_lookup_does_not_verify_unrelated_models(monkeypatch):
    visited = []
    registry = {"models": [{"model_id":"control-a"},{"model_id":"control-b"},{"model_id":"control-c"}]}
    monkeypatch.setattr(model_registry, "_load_registry", lambda: registry)
    def describe(model): visited.append(model["model_id"]); return {**model, "checked":True}
    monkeypatch.setattr(model_registry, "_describe_model", describe)
    assert model_registry.get_model("control-b")["checked"]
    assert visited == ["control-b"]
    assert model_registry.get_model("missing") is None and visited == ["control-b"]
