# Checks the PDF index fingerprint incorporates model identity and vector size so incompatible
# configurations require reindexing.

from app.services.chatbot.indexing_service import _index_fingerprint


# Hold the PDF identity constant to isolate the effect of changing the embedding model or dimension.
def test_embedding_model_and_dimensions_are_part_of_index_fingerprint():
    source_hash = "a" * 64

    baseline = _index_fingerprint(source_hash, "gemini-embedding-2", 768)

    assert len(baseline) == 64
    assert baseline == _index_fingerprint(source_hash, "gemini-embedding-2", 768)
    assert baseline != _index_fingerprint(source_hash, "different-model", 768)
    assert baseline != _index_fingerprint(source_hash, "gemini-embedding-2", 3072)
