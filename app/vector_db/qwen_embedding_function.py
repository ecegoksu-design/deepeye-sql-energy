import threading
import numpy as np
from chromadb.api.types import Documents, Embeddings, EmbeddingFunction
from sentence_transformers import SentenceTransformer


class QwenEmbeddingFunction(EmbeddingFunction):
    """
    A wrapper for the Qwen embedding model.
    It uses the query prompt for the embedding and utilizes a thread lock 
    to safely initialize across parallel workers.
    """
    
    # Class-level lock to prevent race conditions when multiple threads 
    # try to load the model and execute trust_remote_code simultaneously.
    _init_lock = threading.Lock()
    
    def __init__(self, **kwargs):
        # Extract necessary arguments (handling possible names passed from vector_db.py)
        model_name = kwargs.get("model_name", kwargs.get("model_name_or_path"))
        device = kwargs.get("device", "cpu")
        self.normalize_embeddings = kwargs.get("normalize_embeddings", False)

        # Acquire the lock before touching the Hugging Face cache/initialization
        with self._init_lock:
            self._model = SentenceTransformer(
                model_name_or_path=model_name,
                device=device,
                trust_remote_code=True,
                # Explicitly tell accelerate to resolve meta tensors directly to CPU
                model_kwargs={"device_map": "cpu"}
            )

    def __call__(self, input: Documents) -> Embeddings:
        """Generate embeddings for the given documents.

        Args:
            input: Documents to generate embeddings for.

        Returns:
            Embeddings for the documents.
        """
        embeddings = self._model.encode(
            list(input),
            prompt_name="query",
            convert_to_numpy=True,
            normalize_embeddings=self.normalize_embeddings,
        )

        return [np.array(embedding, dtype=np.float32) for embedding in embeddings]