"""
Main script for crawling, embedding, and indexing documents in OpenSearch.
"""

import asyncio
import logging
from typing import List, Dict, Any
import os
from dotenv import load_dotenv

from .crawler import DocumentCrawler
from .embeddings import TextEmbedder
from .opensearch_client import OpenSearchClient, DEFAULT_INDEX_MAPPING

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def process_documents(documents: List[Dict[str, Any]], embedder: TextEmbedder) -> List[Dict[str, Any]]:
    """
    Process documents by adding vector embeddings.
    """
    # Extract text content for embedding
    texts = [doc['content'] for doc in documents]
    
    # Generate embeddings in batch
    embeddings = embedder.embed_batch(texts)
    
    # Add embeddings to documents
    for doc, embedding in zip(documents, embeddings):
        doc['vector_field'] = embedding
        
    return documents

async def main():
    try:
        # Initialize components
        base_url = os.getenv('BASE_URL')
        if not base_url:
            raise ValueError("BASE_URL environment variable is required")
            
        max_depth = int(os.getenv('MAX_CRAWL_DEPTH', '3'))
        index_name = os.getenv('OPENSEARCH_INDEX', 'documents')
        
        crawler = DocumentCrawler(base_url, max_depth=max_depth)
        embedder = TextEmbedder()
        opensearch = OpenSearchClient()
        
        # Create index if it doesn't exist
        opensearch.create_index(index_name, DEFAULT_INDEX_MAPPING)
        
        # Crawl documents
        logger.info(f"Starting crawl of {base_url}")
        documents = await crawler.crawl()
        logger.info(f"Crawled {len(documents)} documents")
        
        # Process documents (add embeddings)
        logger.info("Generating embeddings for documents")
        processed_docs = await process_documents(documents, embedder)
        
        # Index documents
        logger.info(f"Indexing documents in OpenSearch index: {index_name}")
        success = opensearch.bulk_index(index_name, processed_docs)
        
        if success:
            logger.info("Successfully completed crawling and indexing")
        else:
            logger.error("Failed to index some documents")
            
    except Exception as e:
        logger.error(f"Error in main process: {str(e)}")
        raise

if __name__ == "__main__":
    asyncio.run(main()) 