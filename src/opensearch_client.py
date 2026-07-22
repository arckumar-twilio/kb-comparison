"""
OpenSearch client module for document indexing and hybrid search.
"""

from typing import List, Dict, Any
from opensearchpy import OpenSearch, RequestsHttpConnection
from requests_aws4auth import AWS4Auth
import boto3
import os
import logging
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class OpenSearchClient:
    def __init__(self):
        # Load configuration from environment variables
        self.host = os.getenv('OPENSEARCH_HOST')
        self.port = int(os.getenv('OPENSEARCH_PORT', '443'))
        self.region = os.getenv('AWS_REGION', 'us-east-1')
        self.use_ssl = True
        self.verify_certs = True
        
        # Initialize AWS credentials
        credentials = boto3.Session().get_credentials()
        self.awsauth = AWS4Auth(
            credentials.access_key,
            credentials.secret_key,
            self.region,
            'es',
            session_token=credentials.token
        )
        
        # Initialize OpenSearch client
        self.client = OpenSearch(
            hosts=[{'host': self.host, 'port': self.port}],
            http_auth=self.awsauth,
            use_ssl=self.use_ssl,
            verify_certs=self.verify_certs,
            connection_class=RequestsHttpConnection
        )
        
    def create_index(self, index_name: str, mapping: Dict[str, Any]) -> bool:
        """
        Create an OpenSearch index with the specified mapping.
        
        Args:
            index_name: Name of the index to create
            mapping: Index mapping configuration
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            response = self.client.indices.create(
                index=index_name,
                body=mapping
            )
            logger.info(f"Created index {index_name}")
            return True
        except Exception as e:
            logger.error(f"Error creating index {index_name}: {str(e)}")
            return False
            
    def index_document(self, index_name: str, document: Dict[str, Any], doc_id: str = None) -> bool:
        """
        Index a single document.
        
        Args:
            index_name: Target index name
            document: Document to index
            doc_id: Optional document ID
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            response = self.client.index(
                index=index_name,
                body=document,
                id=doc_id,
                refresh=True
            )
            return True
        except Exception as e:
            logger.error(f"Error indexing document: {str(e)}")
            return False
            
    def bulk_index(self, index_name: str, documents: List[Dict[str, Any]]) -> bool:
        """
        Bulk index multiple documents.
        
        Args:
            index_name: Target index name
            documents: List of documents to index
            
        Returns:
            bool: True if successful, False otherwise
        """
        try:
            body = []
            for doc in documents:
                body.extend([
                    {"index": {"_index": index_name}},
                    doc
                ])
                
            response = self.client.bulk(body=body, refresh=True)
            
            if response.get('errors', False):
                logger.error(f"Bulk indexing had errors: {response}")
                return False
                
            logger.info(f"Successfully bulk indexed {len(documents)} documents")
            return True
            
        except Exception as e:
            logger.error(f"Error during bulk indexing: {str(e)}")
            return False
            
    def hybrid_search(self, index_name: str, query_text: str, vector: List[float], 
                     k: int = 10) -> List[Dict[str, Any]]:
        """
        Perform hybrid search combining text and vector similarity.
        
        Args:
            index_name: Index to search
            query_text: Text query for keyword search
            vector: Query vector for semantic search
            k: Number of results to return
            
        Returns:
            List[Dict[str, Any]]: Search results
        """
        try:
            body = {
                "size": k,
                "query": {
                    "bool": {
                        "must": [
                            {
                                "match": {
                                    "content": {
                                        "query": query_text,
                                        "boost": 0.3
                                    }
                                }
                            },
                            {
                                "knn": {
                                    "vector_field": {
                                        "vector": vector,
                                        "k": k,
                                        "boost": 0.7
                                    }
                                }
                            }
                        ]
                    }
                }
            }
            
            response = self.client.search(
                body=body,
                index=index_name
            )
            
            return response['hits']['hits']
            
        except Exception as e:
            logger.error(f"Error during hybrid search: {str(e)}")
            return []

# Example index mapping
DEFAULT_INDEX_MAPPING = {
    "mappings": {
        "properties": {
            "content": {
                "type": "text",
                "analyzer": "standard"
            },
            "vector_field": {
                "type": "knn_vector",
                "dimension": 768,  # For BERT-based models
                "method": {
                    "name": "hnsw",
                    "space_type": "l2",
                    "engine": "nmslib",
                    "parameters": {
                        "ef_construction": 128,
                        "m": 16
                    }
                }
            },
            "url": {"type": "keyword"},
            "title": {"type": "text"},
            "metadata": {
                "properties": {
                    "crawl_time": {"type": "date"},
                    "depth": {"type": "integer"}
                }
            }
        }
    },
    "settings": {
        "index": {
            "number_of_shards": 2,
            "number_of_replicas": 1,
            "knn": True,
            "knn.algo_param.ef_search": 100
        }
    }
} 