"""Local CPU-only E5 ONNX adapter for the bounded V2 index.

No download, remote execution, automatic cloud fallback or silent truncation.
Dependencies are optional and loaded only when constructing the adapter.
"""
import hashlib
from pathlib import Path

MODEL_SHA256 = "4d24e2bc01a447951524466ef533e52944bf48509e6552810bcee1a2711cb02c"
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"


def _sha(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class E5Embedder:
    def __init__(self, model_path, tokenizer_path, *, expected_tokenizer_sha256=None):
        model_path, tokenizer_path = Path(model_path), Path(tokenizer_path)
        if _sha(model_path) != MODEL_SHA256:
            raise ValueError("unexpected E5 model SHA-256")
        tokenizer_sha = _sha(tokenizer_path)
        if expected_tokenizer_sha256 is not None and tokenizer_sha != expected_tokenizer_sha256:
            raise ValueError("unexpected tokenizer SHA-256")
        # Fingerprint the exact tokenizer even where its upstream digest is unverified.
        self.model_id = "e5:" + REVISION + ":" + MODEL_SHA256 + ":" + tokenizer_sha + ":mean-l2-256-v1"
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np = np
        self.tok = Tokenizer.from_file(str(tokenizer_path))
        self.tok.no_truncation()
        self.tok.no_padding()
        self.pad_id = self.tok.token_to_id("<pad>")
        if self.pad_id is None:
            self.pad_id = self.tok.token_to_id("[PAD]")
        if self.pad_id is None:
            raise ValueError("missing pad token")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_path), sess_options=opts,
                                            providers=["CPUExecutionProvider"])
        self.names = {x.name for x in self.session.get_inputs()}
        if not {"input_ids","attention_mask"} <= self.names <= {"input_ids","attention_mask","token_type_ids"}:
            raise ValueError("unsupported E5 input signature")

    def embed(self, texts, *, query):
        if type(query) is not bool or not 1 <= len(texts) <= 8:
            raise ValueError("embedding batch must contain 1..8 texts")
        if any(not isinstance(t,str) or not t.strip() or len(t)>12000 for t in texts):
            raise ValueError("invalid embedding text")
        prefix = "query: " if query else "passage: "
        enc = self.tok.encode_batch([prefix+t for t in texts])
        length = max(len(e.ids) for e in enc)
        if length > 256:
            raise ValueError("E5 input exceeds 256 tokens; segment explicitly")
        np = self.np
        ids = np.full((len(enc),length), self.pad_id, dtype=np.int64)
        mask = np.zeros_like(ids)
        types = np.zeros_like(ids)
        for i,e in enumerate(enc):
            n = len(e.ids)
            ids[i,:n] = e.ids
            mask[i,:n] = e.attention_mask
            types[i,:n] = e.type_ids
        all_inputs = {"input_ids":ids,"attention_mask":mask,"token_type_ids":types}
        out = self.session.run(None,{name:all_inputs[name] for name in self.names})[0]
        if out.shape != (len(enc),length,384):
            raise ValueError("unexpected E5 output shape")
        weights = mask[...,None]
        v = (out*weights).sum(1)/weights.sum(1)
        norm = np.linalg.norm(v,axis=1,keepdims=True)
        if not np.all(np.isfinite(v)) or np.any(norm<=0):
            raise ValueError("invalid E5 embedding")
        return (v/norm).tolist()

