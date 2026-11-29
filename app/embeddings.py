"""Local multilingual retrieval. Research text never leaves the workspace."""
import hashlib
import os
from pathlib import Path
from functools import lru_cache
from tempfile import NamedTemporaryFile

import httpx
import numpy as np


MODEL_ID = 'intfloat/multilingual-e5-small'
REVISION = '614241f622f53c4eeff9890bdc4f31cfecc418b3'
MODEL_FILE = 'model_qint8_avx512_vnni.onnx'
MODEL_FILES = {
    MODEL_FILE: 'dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88',
    'tokenizer.json': '0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39',
}
DEFAULT_PATH = Path(__file__).resolve().parents[1] / '.hyper-science' / 'models' / 'multilingual-e5-small'


class EmbeddingsUnavailable(Exception):
    pass


def file_hash(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def model_path():
    return Path(os.environ.get('HYPER_SCIENCE_EMBEDDINGS_DIR') or DEFAULT_PATH)


def install_model(path):
    path.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for name, expected in MODEL_FILES.items():
            destination = path / name
            if destination.is_file() and file_hash(destination) == expected:
                continue
            url = f'https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/onnx/{name}'
            temp = None
            try:
                with client.stream('GET', url, params={'download':'true'}) as response:
                    response.raise_for_status()
                    with NamedTemporaryFile(dir=path, prefix='embedding-', delete=False) as handle:
                        temp = Path(handle.name)
                        for chunk in response.iter_bytes(1024 * 1024):
                            handle.write(chunk)
                if file_hash(temp) != expected:
                    raise ValueError(f'Unexpected SHA-256 for {name}')
                temp.replace(destination)
            finally:
                if temp is not None:
                    temp.unlink(missing_ok=True)


@lru_cache(maxsize=2)
def load_model(path):
    if not all((path / name).is_file() for name in MODEL_FILES):
        raise EmbeddingsUnavailable('model_files_missing')
    if any(file_hash(path / name) != sha for name, sha in MODEL_FILES.items()):
        raise EmbeddingsUnavailable('model_integrity_failed')
    try:
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except (ImportError, OSError) as exc:
        raise EmbeddingsUnavailable('runtime_unavailable') from exc
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path / MODEL_FILE), sess_options=options,
                                   providers=['CPUExecutionProvider'])
    tokenizer = Tokenizer.from_file(str(path / 'tokenizer.json'))
    tokenizer.enable_truncation(max_length=384)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id('<pad>'), pad_token='<pad>')
    return session, tokenizer


def semantic_scores(query, documents):
    """Return similarities and a concrete backend receipt for the run journal."""
    if not documents:
        return [], {'status':'empty'}
    try:
        session, tokenizer = load_model(model_path())
        texts = [f'query: {query}', *(f'passage: {value}' for value in documents)]
        embeddings = []
        inputs = {item.name for item in session.get_inputs()}
        for start in range(0, len(texts), 12):
            batch = tokenizer.encode_batch(texts[start:start+12])
            mask = np.asarray([item.attention_mask for item in batch], dtype=np.int64)
            values = {'input_ids':np.asarray([item.ids for item in batch], dtype=np.int64),
                      'attention_mask':mask,
                      'token_type_ids':np.asarray([item.type_ids for item in batch], dtype=np.int64)}
            hidden = session.run(['last_hidden_state'], {key:values[key] for key in inputs})[0]
            pooled = (hidden * mask[:,:,None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
            embeddings.extend(pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12))
        vectors = np.asarray(embeddings)
        scores = [round(float(value), 6) for value in vectors[1:] @ vectors[0]]
        return scores, {'status':'completed','model':MODEL_ID,'revision':REVISION,'count':len(documents),'external_calls':0}
    except Exception as exc:
        reason = str(exc) if isinstance(exc, EmbeddingsUnavailable) else type(exc).__name__
        return [None] * len(documents), {'status':'unavailable','reason':reason,'external_calls':0}


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Install the pinned local Hyper Science embedding model')
    parser.add_argument('command', choices=['install'])
    parser.parse_args()
    install_model(model_path())
    print(f'{MODEL_ID}@{REVISION} installed and verified.')
