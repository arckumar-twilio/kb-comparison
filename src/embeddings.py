"""
Text embedding module using sentence-transformers.
"""

from typing import List
from sentence_transformers import SentenceTransformer
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class TextEmbedder:
    def __init__(self, model_name: str = 'all-MiniLM-L6-v2'):
        """
        Initialize the text embedder with a sentence transformer model.
        
        Args:
            model_name: Name of the sentence transformer model to use
        """
        logger.info(f"Loading model: {model_name}")
        self.model = SentenceTransformer(model_name)
        self.vector_dimension = self.model.get_sentence_embedding_dimension()
        logger.info(f"Model loaded. Vector dimension: {self.vector_dimension}")
        
    def embed_text(self, text: str) -> List[float]:
        """
        Generate embeddings for a single text string.
        
        Args:
            text: Input text to embed
            
        Returns:
            List[float]: Vector embedding
        """
        try:
            embedding = self.model.encode(text)
            return embedding.tolist()
        except Exception as e:
            logger.error(f"Error generating embedding: {str(e)}")
            raise
            
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts in batch.
        
        Args:
            texts: List of input texts to embed
            
        Returns:
            List[List[float]]: List of vector embeddings
        """
        try:
            embeddings = self.model.encode(texts)
            return embeddings.tolist()
        except Exception as e:
            logger.error(f"Error generating batch embeddings: {str(e)}")
            raise 