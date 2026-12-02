"""medSpaCy ConText modifiers as the negation/speculation cue and scope baseline for BiomedBERT Phase 1; runs in the WSL
clinical NLP environment (venv-clinical).

stdin:  {"documents": [{"id": str, "text": str}, ...]}
stdout: {"tool": {"name", "version", "pipes"}, "documents": [{"id", "modifiers": [{"category", "start", "end",
         "scope_start", "scope_end"}]}]}
Modifiers are ConText's own rule matches with their scope windows, read from the context graph. ConText records no
modifiers when a text has no target entities, so every non-punctuation token is given to it as a one-token target; that
changes no rule, it only lets ConText run. No network access, nothing kept, no MedTwin imports.
"""
import json
import sys


def main() -> int:
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="ERROR")  # PyRuSH logs tokens at DEBUG; text must not reach any log
    import medspacy
    from spacy.tokens import Span

    request = json.load(sys.stdin)
    nlp = medspacy.load(medspacy_enable=["medspacy_pyrush", "medspacy_context"])
    sentences, context = nlp.get_pipe("medspacy_pyrush"), nlp.get_pipe("medspacy_context")
    out = []
    for item in request["documents"]:
        doc = sentences(nlp.make_doc(item["text"]))
        doc.ents = [Span(doc, i, i + 1, label="TOKEN") for i, token in enumerate(doc) if not (token.is_punct or token.is_space)]
        doc = context(doc)
        modifiers = []
        for modifier in doc._.context_graph.modifiers:
            start, end = modifier.modifier_span
            scope_start, scope_end = modifier.scope_span
            modifiers.append({"category": modifier.category, "start": doc[start:end].start_char, "end": doc[start:end].end_char,
                              "scope_start": doc[scope_start:scope_end].start_char, "scope_end": doc[scope_start:scope_end].end_char})
        out.append({"id": item["id"], "modifiers": modifiers})
    json.dump({"tool": {"name": "medspacy", "version": medspacy.__version__, "pipes": nlp.pipe_names}, "documents": out},
              sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
