"""Batch scispaCy NER for the BiomedBERT Phase 1 baselines; runs in the WSL NLP environment (venv-nlp).

stdin:  {"model": "en_ner_bc5cdr_md", "documents": [{"id": str, "text": str}, ...]}
stdout: {"model": {"name", "version", "spacy"}, "documents": [{"id", "entities": [{"label", "start", "end"}]}]}
No network access, nothing kept, no MedTwin imports (that environment has spaCy only).
"""
import json
import sys


def main() -> int:
    request = json.load(sys.stdin)
    import spacy

    nlp = spacy.load(request["model"])
    nlp.select_pipes(disable=[pipe for pipe in ("parser", "lemmatizer") if pipe in nlp.pipe_names])
    documents = request["documents"]
    out = []
    for item, doc in zip(documents, nlp.pipe([d["text"] for d in documents])):
        out.append({"id": item["id"], "entities": [{"label": e.label_, "start": e.start_char, "end": e.end_char} for e in doc.ents]})
    json.dump({"model": {"name": request["model"], "version": nlp.meta.get("version"), "spacy": spacy.__version__},
               "documents": out}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
