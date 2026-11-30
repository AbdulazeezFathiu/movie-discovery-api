
from functools import lru_cache
from pathlib import Path

import numpy as np

from django.conf import settings


MODEL_DIR = Path(settings.BASE_DIR) / "onnx_model"
MODEL_PATH = MODEL_DIR / "onnx" / "model.onnx"
TOKENIZER_PATH = MODEL_DIR / "tokenizer.json"

EMBEDDING_DIMENSION = 384


@lru_cache(maxsize=1)
def get_onnx_tokenizer():
    """
    Load the pretrained tokenizer without Transformers
    or PyTorch.
    """
    from tokenizers import Tokenizer

    if not TOKENIZER_PATH.is_file():
        raise FileNotFoundError(
            f"ONNX tokenizer not found: {TOKENIZER_PATH}"
        )

    tokenizer = Tokenizer.from_file(
        str(TOKENIZER_PATH)
    )

    tokenizer.enable_truncation(max_length=256)

    return tokenizer


def build_onnx_session(num_threads=1):
    """
    Create an ONNX Runtime session for the embedding model.

    The web process uses a single thread to keep memory and CPU
    low on small instances. Offline jobs such as generating movie
    embeddings can ask for more threads.
    """
    import onnxruntime as ort

    if not MODEL_PATH.is_file():
        raise FileNotFoundError(
            f"ONNX model not found: {MODEL_PATH}"
        )

    options = ort.SessionOptions()

    options.intra_op_num_threads = num_threads
    options.inter_op_num_threads = 1
    options.execution_mode = (
        ort.ExecutionMode.ORT_SEQUENTIAL
    )

    # Conservative memory settings for the web process
    options.enable_cpu_mem_arena = False

    return ort.InferenceSession(
        str(MODEL_PATH),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )


@lru_cache(maxsize=1)
def get_onnx_session():
    """
    Load ONNX Runtime once per Django worker.
    """
    return build_onnx_session(num_threads=1)


def _run_model(session, encodings):
    """
    Run the transformer on a padded batch and return
    L2-normalised, mean-pooled sentence embeddings.
    """
    input_ids = np.asarray(
        [item.ids for item in encodings],
        dtype=np.int64,
    )

    attention_mask = np.asarray(
        [item.attention_mask for item in encodings],
        dtype=np.int64,
    )

    token_type_ids = np.asarray(
        [item.type_ids for item in encodings],
        dtype=np.int64,
    )

    available_inputs = {
        item.name for item in session.get_inputs()
    }

    inputs = {
        "input_ids": input_ids,
        "attention_mask": attention_mask,
        "token_type_ids": token_type_ids,
    }

    inputs = {
        name: value
        for name, value in inputs.items()
        if name in available_inputs
    }

    outputs = session.run(None, inputs)

    # Transformer output: [batch, tokens, hidden_size]
    token_embeddings = np.asarray(
        outputs[0],
        dtype=np.float32,
    )

    if (
        token_embeddings.ndim != 3
        or token_embeddings.shape[-1] != EMBEDDING_DIMENSION
    ):
        raise ValueError(
            "Unexpected ONNX model output shape: "
            f"{token_embeddings.shape}"
        )

    # Mask padding tokens during mean pooling
    mask = attention_mask[:, :, None].astype(
        np.float32
    )

    summed = np.sum(token_embeddings * mask, axis=1)

    counts = np.maximum(np.sum(mask, axis=1), 1e-9)

    embeddings = summed / counts

    # L2 normalisation
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)

    if not np.all(np.isfinite(norms)) or np.any(norms == 0):
        raise ValueError(
            "Invalid ONNX embedding generated."
        )

    return (embeddings / norms).astype(np.float32)


def encode_texts_onnx(texts, batch_size=32, session=None):
    """
    Encode many texts into normalised 384-dimensional
    embeddings, in padded batches.

    Uses the same tokenizer, model, mean pooling and
    normalisation as encode_query_onnx, so stored movie
    vectors and live query vectors are directly comparable.
    """
    texts = list(texts)

    if not texts:
        return np.zeros((0, EMBEDDING_DIMENSION), dtype=np.float32)

    if any(not isinstance(t, str) or not t.strip() for t in texts):
        raise ValueError("Texts must be non-empty strings.")

    tokenizer = get_onnx_tokenizer()
    session = session or get_onnx_session()

    batches = []

    for start in range(0, len(texts), batch_size):
        chunk = texts[start:start + batch_size]

        encodings = tokenizer.encode_batch(chunk)

        # Pad to the longest text in this batch
        longest = max(len(item.ids) for item in encodings)
        for item in encodings:
            item.pad(longest)

        batches.append(_run_model(session, encodings))

    return np.vstack(batches)


def encode_query_onnx(query):
    """
    Convert text into a normalized 384-dimensional
    sentence embedding.

    Uses the same model family, mean pooling and
    L2 normalization as our stored movie embeddings.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Query must not be empty.")

    return encode_texts_onnx([query])[0]
