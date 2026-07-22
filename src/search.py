"""
Script to demonstrate hybrid search functionality.
"""

import argparse
import logging
from typing import List, Dict, Any
from dotenv import load_dotenv

from .embeddings import TextEmbedder
from .opensearch_client import OpenSearchClient

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def format_results(results: List[Dict[str, Any]]) -> str:
    """Format search results for display."""
    output = []
    for i, hit in enumerate(results, 1):
        source = hit['_source']
        score = hit['_score']
        output.extend([
            f"\n{i}. Score: {score:.4f}",
            f"Title: {source.get('title', 'N/A')}",
            f"URL: {source.get('url', 'N/A')}",
            "\nExcerpt:",
            f"{source.get('content', 'N/A')[:300]}...\n"
        ])
    return "\n".join(output)

def main():
    parser = argparse.ArgumentParser(description="Hybrid search using OpenSearch")
    parser.add_argument("query", help="Search query")
    parser.add_argument("--k", type=int, default=5, help="Number of results to return")
    parser.add_argument("--index", default="documents", help="OpenSearch index to search")
    args = parser.parse_args()
    
    try:
        # Initialize components
        embedder = TextEmbedder()
        opensearch = OpenSearchClient()
        
        # Generate query embedding
        query_vector = embedder.embed_text(args.query)
        
        # Perform hybrid search
        results = opensearch.hybrid_search(
            index_name=args.index,
            query_text=args.query,
            vector=query_vector,
            k=args.k
        )
        
        # Display results
        if results:
            print(f"\nTop {len(results)} results for query: '{args.query}'")
            print(format_results(results))
        else:
            print("No results found.")
            
    except Exception as e:
        logger.error(f"Error during search: {str(e)}")
        raise

if __name__ == "__main__":
    main() 