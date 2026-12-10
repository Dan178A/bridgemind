"""Embeddings deterministas por feature hashing.

No se descarga ningún modelo ni se hace red: el mismo texto produce siempre el
mismo vector, en cualquier plataforma, lo que hace reproducibles la ingesta y
las pruebas. El vector se normaliza a norma unitaria para que la distancia
coseno de Qdrant sea comparable entre documentos de distinta longitud.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections.abc import Iterator

EMBEDDING_DIMENSION = 256
_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
_CHAR_NGRAM_WEIGHT = 0.35
_MIN_NGRAM_TOKEN_LENGTH = 4


def normalize_text(text: str) -> str:
    """Minúsculas sin acentos, para tokenizar de forma estable."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    return ascii_text.lower()


def tokenize(text: str) -> list[str]:
    """Tokens alfanuméricos en minúsculas y sin acentos."""
    return _TOKEN_PATTERN.findall(normalize_text(text))


def _features(text: str) -> Iterator[tuple[str, float]]:
    """Token completo con peso 1.0 y trigramas de carácter con peso reducido."""
    for token in tokenize(text):
        yield token, 1.0
        if len(token) >= _MIN_NGRAM_TOKEN_LENGTH:
            padded = f"_{token}_"
            for index in range(len(padded) - 2):
                yield padded[index : index + 3], _CHAR_NGRAM_WEIGHT


def _bucket_and_sign(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("ascii"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    return value % EMBEDDING_DIMENSION, 1.0 if value & 1 else -1.0


def embed_text(text: str) -> list[float]:
    """Vector L2-normalizado de dimensión fija para un texto arbitrario."""
    vector = [0.0] * EMBEDDING_DIMENSION
    for feature, weight in _features(text):
        bucket, sign = _bucket_and_sign(feature)
        vector[bucket] += sign * weight
    norm = math.sqrt(sum(component * component for component in vector))
    if norm == 0.0:
        return vector
    return [component / norm for component in vector]
