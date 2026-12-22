"""IA de semelhança do Adam (A2): sugere ações para frases que as regras não entendem.

Corre dentro do servidor, sem internet. Só ordena capacidades que o utilizador já pode usar:
nunca decide, nunca executa e nunca guarda a frase. Sem modelo, o Adam funciona só com regras.
"""
import json
import logging
import threading
from pathlib import Path

from appgenesis.config.settings import adam_similarity_model_dir
from .catalog import CAPABILITIES, normalize

logger = logging.getLogger(__name__)
EXAMPLES_FILE = Path(__file__).parent / "data" / "exemplos.json"
MAX_SUGGESTIONS = 3
_index = None


def examples():
    """[(frase, capacidade)] iguais para todas as entidades: os nomes já estão trocados pelo tipo."""
    pairs = [(normalize(phrase), item.key) for item in CAPABILITIES for phrase in item.phrases]
    stored = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
    return list(dict.fromkeys(pairs + [(item["frase"], item["capacidade"]) for item in stored]))


def _load_encoder(folder):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    # Um só núcleo e sem reserva de memória: o servidor é partilhado com a aplicação e a base de dados.
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    session = ort.InferenceSession(str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(128)
    wanted = {item.name for item in session.get_inputs()}

    def encode(text):
        ids = np.array([tokenizer.encode("query: " + text).ids])
        feeds = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        vector = session.run(None, {name: value for name, value in feeds.items() if name in wanted})[0][0].mean(0)
        return vector / np.linalg.norm(vector)

    return encode


def load(encoder=None):
    """Prepara o índice. Uma falha deixa o Adam só com regras."""
    global _index
    try:
        encode = encoder or _load_encoder(Path(adam_similarity_model_dir()))
        _index = (encode, [(encode(phrase), key) for phrase, key in examples()])
        logger.info("Adam: IA de semelhança pronta (%s exemplos).", len(_index[1]))
    except Exception as exc:
        _index = None
        logger.error("Adam: IA de semelhança indisponível type=%s", type(exc).__name__)


def start():
    """Carrega em segundo plano, no arranque: nunca dentro de um pedido, que bloqueia a entidade."""
    if adam_similarity_model_dir():
        threading.Thread(target=load, name="adam-similarity", daemon=True).start()


def ready():
    return _index is not None


def suggest(text, allowed):
    """Até três capacidades, por ordem de semelhança, só entre as permitidas. Vazio se a IA não estiver pronta."""
    index = _index
    if index is None or not text.strip() or not allowed:
        return []
    encode, vectors = index
    try:
        question = encode(text)
        best = {}
        for vector, key in vectors:
            if key in allowed:
                best[key] = max(best.get(key, -1.0), float(vector @ question))
    except Exception as exc:
        logger.error("Adam: sugestão falhou type=%s", type(exc).__name__)
        return []
    return sorted(best, key=best.get, reverse=True)[:MAX_SUGGESTIONS]
