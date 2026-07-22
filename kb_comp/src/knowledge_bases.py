"""Simple knowledge base interface for AWS Kendra, Bedrock, and Custom KB."""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, Union, List
import boto3
import os
import requests
from dataclasses import dataclass
from llama_index.retrievers.bedrock import AmazonKnowledgeBasesRetriever
from llama_index.retrievers.kendra import AmazonKendraRetriever
import json
import logging
from dotenv import load_dotenv
from openai import OpenAI
load_dotenv('/src/.env')
logger = logging.getLogger(__name__)

@dataclass
class RetrievalConfig:
    """Configuration for retrieval methods."""
    number_of_results: int = 4  # Default to 4 results as per examples
    search_type: str = "HYBRID"  # HYBRID for Bedrock, not used for Kendra
    filter_key: Optional[str] = None
    filter_value: Optional[str] = None
    # Enhanced filtering options for Kendra data source filtering
    data_source_id: Optional[str] = None  # Specific data source ID
    source_uri_contains: Optional[str] = None  # Filter by source URI pattern
    filter_operation: str = "EqualsTo"  # EqualsTo, ContainsAny, ContainsAll, etc.
    
    # Custom KB specific parameters
    index_names: Optional[List[str]] = None  # List of index names for custom KB
    top_k: int = 10  # Number of results to retrieve
    similarity_threshold: float = 0.7  # Similarity threshold for filtering
    include_raw_text: bool = False  # Whether to include raw text in response
    reranking: bool = False  # Whether to enable reranking
    api_key: Optional[str] = None  # API key for custom KB
    base_url: str = "http://0.0.0.0:8000"  # Base URL for custom KB API

class BaseKnowledgeBase(ABC):
    """Base class for knowledge base implementations."""
    
    def __init__(
        self, 
        client: Optional[boto3.client], 
        knowledge_base_id: str,
        use_llama_index: bool = False,
        retrieval_config: Optional[RetrievalConfig] = None,
        s3_source: Optional[bool] = True
    ):
        """Initialize with boto3 client and knowledge base ID.
        
        Args:
            client: Boto3 client with proper credentials (None for custom KB)
            knowledge_base_id: ID of the knowledge base to query
            use_llama_index: Whether to use LlamaIndex retriever instead of direct API
            retrieval_config: Optional configuration for retrieval methods
        """
        self.client = client
        self.knowledge_base_id = knowledge_base_id
        self.use_llama_index = use_llama_index
        self.retrieval_config = retrieval_config or RetrievalConfig()
        # Extract credentials from boto3 client if available
        self.credentials = client._get_credentials() if client else None
        self.s3_source = s3_source

        # Load URL mapping if file exists (only needed for some KB types)
        self.url_mapping = {}
        try:
            import json
            path = '/Users/zbadash/Work/os_poc/data/url_mapping.json'
            with open(path, 'r') as f:
                self.url_mapping = json.load(f)
        except FileNotFoundError:
            # URL mapping not available, continue without it
            pass
    
    def _build_retrieval_config(self) -> Dict[str, Any]:
        """Build base retrieval configuration."""
        config = {
            "numberOfResults": self.retrieval_config.number_of_results
        }
        
        # Handle data source filtering
        if self.retrieval_config.data_source_id:
            config["filter"] = {
                "equals": {
                    "key": "_data_source_id",
                    "value": self.retrieval_config.data_source_id
                }
            }
        elif self.retrieval_config.source_uri_contains:
            config["filter"] = {
                "contains": {
                    "key": "_source_uri",
                    "value": self.retrieval_config.source_uri_contains
                }
            }
        elif self.retrieval_config.filter_key and self.retrieval_config.filter_value:
            config["filter"] = {
                "equals": {
                    "key": self.retrieval_config.filter_key,
                    "value": self.retrieval_config.filter_value
                }
            }
            
        return config
    
    @abstractmethod
    def retrieve(self, query: str) -> Dict[str, Any]:
        """Query the knowledge base.
        
        Args:
            query: The question or query text
            
        Returns:
            Dict containing the response and metadata
        """
        pass

class BedrockKnowledgeBase(BaseKnowledgeBase):
    """AWS Bedrock Knowledge Base implementation."""
    
    def _build_bedrock_config(self) -> Dict[str, Any]:
        """Build retrieval configuration for Bedrock."""
        base_config = self._build_retrieval_config()
        return {
            "vectorSearchConfiguration": {
                "numberOfResults": base_config["numberOfResults"],
                "overrideSearchType": self.retrieval_config.search_type,
                **({"filter": base_config["filter"]} if "filter" in base_config else {})
            }
        }
    
    def retrieve(self, query: str) -> Dict[str, Any]:
        """Query Bedrock Knowledge Base."""
        if self.use_llama_index:
            # Get credentials from the boto3 client
            creds = self.credentials
            retriever = AmazonKnowledgeBasesRetriever(
                knowledge_base_id=self.knowledge_base_id,
                aws_access_key_id=creds.access_key,
                aws_secret_access_key=creds.secret_key,
                aws_session_token=creds.token,
                region_name=self.client.meta.region_name,
                retrieval_config=self._build_bedrock_config()
            )
            nodes = retriever.retrieve(query)
            return {
                "source": "llama_index",
                "results": [
                    {"text": node.text, 
                     "metadata": node.metadata, 
                     "score": node.score, 
                     "url": json.loads(node.text)["url"]}
                    for node in nodes
                ]
            }
        else:
            response = self.client.retrieve(
                knowledgeBaseId=self.knowledge_base_id,
                retrievalQuery={
                    'text': query
                }
            )
            return response

class KendraKnowledgeBase(BaseKnowledgeBase):
    """AWS Kendra knowledge base implementation."""
    
    def _build_kendra_config(self) -> Dict[str, Any]:
        """Build query configuration for Kendra."""
        base_config = self._build_retrieval_config()
        config = {
            "PageSize": base_config["numberOfResults"]
        }
        
        if "filter" in base_config:
            config["AttributeFilter"] = {
                "EqualsTo": {
                    "Key": base_config["filter"]["equals"]["key"],
                    "Value": {"StringValue": base_config["filter"]["equals"]["value"]}
                }
            }
            
        return config
    
    def retrieve(self, query: str) -> Dict[str, Any]:
        """Query Kendra index."""
        if self.use_llama_index:
            # Get credentials from the boto3 client
            creds = self.credentials
            retriever = AmazonKendraRetriever(
                index_id=self.knowledge_base_id,
                aws_access_key_id=creds.access_key,
                aws_secret_access_key=creds.secret_key,
                aws_session_token=creds.token,
                region_name=self.client.meta.region_name,
                query_config=self._build_kendra_config()
            )
            nodes = retriever.retrieve(query)
            
            return {
                "source": "llama_index",
                "results": [
                    {"text": node.text, 
                     "metadata": node.metadata, 
                     "score": node.score, 
                     "url": node.metadata["source"] if not self.s3_source else self.url_mapping[node.metadata["title"]]
                     }
                    for node in nodes
                ]
            }
        else:
            response = self.client.retrieve(
                IndexId=self.knowledge_base_id,
                QueryText=query
            )
            return response


class CustomKnowledgeBase(BaseKnowledgeBase):
    """Custom Knowledge Base implementation for local API."""
    
    def __init__(
        self, 
        base_url: str = "",
        api_key: Optional[str] = None,
        retrieval_config: Optional[RetrievalConfig] = None,
        **kwargs
    ):
        """Initialize Custom Knowledge Base.
        
        Args:
            base_url: Base URL of the custom knowledge base API
            api_key: API key for authentication
            retrieval_config: Configuration for retrieval parameters
            **kwargs: Additional arguments (unused for custom KB)
        """
        # Custom KB doesn't need boto3 client, so we pass None
        super().__init__(
            client=None, 
            knowledge_base_id="custom",  # Not used for custom KB
            retrieval_config=retrieval_config or RetrievalConfig(),
            **kwargs
        )
        self.base_url = base_url.rstrip('/')
        self.api_key = os.getenv("CUSTOM_KB_API_KEY") or self.retrieval_config.api_key
        self.endpoint = f"{self.base_url}/api-e2-ai-gateway/v1/knowledge-base/retrieve"
        
    def _build_custom_payload(self, query: str) -> Dict[str, Any]:
        """Build request payload for custom KB API.
        
        Args:
            query: The search query
            
        Returns:
            Dict containing the API request payload
        """
        # Reason: Match the successful curl example parameter order and keep original case for search_type
        payload = {
            "query": query,
            "index_names": self.retrieval_config.index_names,
            "search_type": self.retrieval_config.search_type,
            "top_k": self.retrieval_config.top_k,
            "similarity_threshold": self.retrieval_config.similarity_threshold,
            "include_raw_text": self.retrieval_config.include_raw_text,
            "reranking": self.retrieval_config.reranking
        }
        
        # Log payload validation info
        logger.debug(f"Built payload with search_type: {payload['search_type']}, top_k: {self.retrieval_config.top_k}")
        
        return payload
    
    def _build_headers(self) -> Dict[str, str]:
        """Build HTTP headers for the request.
        
        Returns:
            Dict containing HTTP headers
        """
        headers = {
            "accept": "application/json",
            "Content-Type": "application/json"
        }
        
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
            
        return headers
    
    def retrieve(self, query: str) -> Dict[str, Any]:
        """Query the custom knowledge base API.
        
        Args:
            query: The question or query text
            
        Returns:
            Dict containing the response and metadata
            
        Raises:
            requests.RequestException: If the API request fails
        """
        payload = self._build_custom_payload(query)
        headers = self._build_headers()
        
        # Enhanced logging for debugging 422 errors
        logger.debug("=== CUSTOM KB API REQUEST DEBUG ===")
        logger.debug(f"Endpoint: {self.endpoint}")
        logger.debug(f"Query: {query}")
        logger.debug(f"Headers: {json.dumps(headers, indent=2)}")
        logger.debug(f"Payload: {json.dumps(payload, indent=2)}")
        
        # Log the exact curl equivalent for comparison
        curl_headers = " ".join([f"-H '{k}: {v}'" for k, v in headers.items()])
        curl_data = json.dumps(payload, indent=2).replace('\n', '\n  ')
        logger.debug(f"Equivalent curl command:")
        logger.debug(f"curl -X 'POST' '{self.endpoint}' {curl_headers} -d '{json.dumps(payload)}'")
        logger.debug("=====================================")
        
        try:
            response = requests.post(
                self.endpoint,
                json=payload,
                headers=headers,
                timeout=30  # 30 second timeout
            )
            
            # Log response details for debugging
            logger.debug(f"Response Status Code: {response.status_code}")
            logger.debug(f"Response Headers: {dict(response.headers)}")
            
            # If we get an error response, log the response body before raising
            if not response.ok:
                try:
                    error_body = response.json()
                    logger.error(f"API Error Response Body: {json.dumps(error_body, indent=2)}")
                except:
                    logger.error(f"API Error Response Text: {response.text}")
            
            response.raise_for_status()
            
            api_response = response.json()
            logger.debug(f"Successful API Response: {json.dumps(api_response, indent=2)}")
            
            # Transform response to match the expected format
            return {
                "source": "custom_kb",
                "endpoint": self.endpoint,
                "query": query,
                "raw_response": api_response,
                "results": self._transform_results(api_response)
            }
            
        except requests.RequestException as e:
            logger.error(f"Request Exception occurred: {str(e)}")
            # Return error information in a consistent format
            return {
                "source": "custom_kb",
                "endpoint": self.endpoint,
                "query": query,
                "error": str(e),
                "results": []
            }
    
    def _transform_results(self, api_response: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Transform API response to standardized format.
        
        Args:
            api_response: Raw response from the custom KB API
            
        Returns:
            List of transformed result dictionaries
        """
        # Reason: Transform custom KB response to match format expected by evaluation scripts
        results = []
        
        # Handle different possible response structures
        if "results" in api_response:
            raw_results = api_response["results"]
        elif "documents" in api_response:
            raw_results = api_response["documents"]
        elif isinstance(api_response, list):
            raw_results = api_response
        else:
            # If structure is unknown, try to extract meaningful data
            raw_results = [api_response] if api_response else []
        
        for item in raw_results:
            if isinstance(item, dict):
                # Extract URL from multiple possible locations in the response
                url = self._extract_url_from_item(item)
                
                result = {
                    "text": item.get("text", item.get("content", "")),
                    "score": item.get("score", item.get("similarity", 0.0)),
                    "metadata": item.get("metadata", {}),
                    "url": url
                }
                results.append(result)
        
        return results
    
    def _extract_url_from_item(self, item: Dict[str, Any]) -> str:
        """Extract URL from a document item with multiple fallback options.
        
        Args:
            item: Document item from the API response
            
        Returns:
            Extracted URL string, empty string if not found
        """
        # Only parse metadata.additional.uri
        metadata = item.get("metadata", {})
        return metadata['additional']['attributes']['_source_uri']
        # if isinstance(metadata, dict):
        #     additional = metadata.get("additional", {})
        #     if isinstance(additional, dict) and "uri" in additional:
        #         return additional["uri"]
        
        # Fallback options
        # return item.get("source", "")


class AIAKnowledgeBase(BaseKnowledgeBase):
    """AIA Knowledge Base using Twilio Knowledge Search API."""

    DEFAULT_ENDPOINT = "https://knowledge.twilio.com/v1/Knowledge/Search"

    def __init__(
        self,
        knowledge_ids: List[str],
        base_url: Optional[str] = None,
        retrieval_config: Optional[RetrievalConfig] = None,
        account_sid: Optional[str] = None,
        auth_token: Optional[str] = None,
        **kwargs
    ):
        """Initialize AIA Knowledge Base.

        Args:
            knowledge_ids: List of AIA knowledge IDs to search
            base_url: Optional custom endpoint URL (defaults to DEFAULT_ENDPOINT)
            retrieval_config: Configuration for retrieval parameters
            account_sid: Twilio Account SID (defaults to TWILIO_ACCOUNT_SID env var)
            auth_token: Twilio Auth Token (defaults to TWILIO_AUTH_TOKEN env var)
            **kwargs: Additional arguments (unused)
        """
        # AIA KB doesn't need boto3 client
        super().__init__(
            client=None,
            knowledge_base_id="aia",  # Not used for AIA KB
            retrieval_config=retrieval_config or RetrievalConfig(),
            **kwargs
        )

        self.knowledge_ids = knowledge_ids
        self.endpoint = base_url or self.DEFAULT_ENDPOINT

        # Get credentials from params or environment
        self.account_sid = account_sid or os.getenv("TWILIO_ACCOUNT_SID")
        self.auth_token = auth_token or os.getenv("TWILIO_AUTH_TOKEN")

        if not self.account_sid or not self.auth_token:
            raise ValueError(
                "Twilio credentials required. Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN "
                "environment variables or pass account_sid and auth_token parameters."
            )

    def retrieve(self, query: str) -> Dict[str, Any]:
        """Query the AIA Knowledge Search API.

        Args:
            query: The question or query text

        Returns:
            Dict containing the response and metadata
        """
        payload = {
            "query": query,
            "top": self.retrieval_config.number_of_results,
            "knowledge_ids": self.knowledge_ids
        }

        logger.debug("=== AIA KB API REQUEST DEBUG ===")
        logger.debug(f"Endpoint: {self.endpoint}")
        logger.debug(f"Query: {query}")
        logger.debug(f"Payload: {json.dumps(payload, indent=2)}")
        logger.debug("================================")

        try:
            response = requests.post(
                self.endpoint,
                json=payload,
                auth=(self.account_sid, self.auth_token),
                headers={"Content-Type": "application/json"},
                timeout=30
            )

            logger.debug(f"Response Status Code: {response.status_code}")

            if not response.ok:
                try:
                    error_body = response.json()
                    logger.error(f"API Error Response Body: {json.dumps(error_body, indent=2)}")
                except:
                    logger.error(f"API Error Response Text: {response.text}")

            response.raise_for_status()

            api_response = response.json()
            logger.debug(f"Successful API Response: {json.dumps(api_response, indent=2)}")

            return {
                "source": "aia_kb",
                "endpoint": self.endpoint,
                "query": query,
                "raw_response": api_response,
                "results": self._transform_results(api_response)
            }

        except requests.RequestException as e:
            logger.error(f"Request Exception occurred: {str(e)}")
            return {
                "source": "aia_kb",
                "endpoint": self.endpoint,
                "query": query,
                "error": str(e),
                "results": []
            }

    def _transform_results(self, api_response: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Transform API response to standardized format.

        Args:
            api_response: Raw response from the AIA Knowledge Search API

        Returns:
            List of transformed result dictionaries
        """
        results = []

        chunks = api_response.get("chunks", [])
        for chunk in chunks:
            # Extract URL from metadata
            metadata = chunk.get("metadata", {})
            url = metadata.get("final_source") or metadata.get("source", "")

            result = {
                "text": chunk.get("content", ""),
                "score": chunk.get("score", 0.0),
                "metadata": metadata,
                "url": url
            }
            results.append(result)

        return results


class LLMPreprocessedCustomKnowledgeBase(CustomKnowledgeBase):
    """Custom Knowledge Base with LLM-based query preprocessing.
    
    This class extends CustomKnowledgeBase to preprocess queries using an OpenAI LLM
    before sending them to the retrieval API. The LLM generates a more detailed version
    of the query which can improve retrieval results.
    """
    
    def __init__(
        self,
        base_url: str = "",
        api_key: Optional[str] = None,
        retrieval_config: Optional[RetrievalConfig] = None,
        llm_prompt: str = "Answer the following query about Twilio in one paragraph - {query}",
        openai_api_key: Optional[str] = None,
        model: str = "gpt-4o-mini",
        **kwargs
    ):
        """Initialize LLM-Preprocessed Custom Knowledge Base.
        
        Args:
            base_url: Base URL of the custom knowledge base API
            api_key: API key for authentication with the KB API
            retrieval_config: Configuration for retrieval parameters
            llm_prompt: Prompt template for LLM preprocessing (must contain {query} placeholder)
            openai_api_key: OpenAI API key (defaults to OPENAI_API_KEY env var)
            model: OpenAI model to use for preprocessing (default: gpt-4o-mini)
            **kwargs: Additional arguments passed to CustomKnowledgeBase
        """
        super().__init__(
            base_url=base_url,
            api_key=api_key,
            retrieval_config=retrieval_config,
            **kwargs
        )
        
        self.llm_prompt = llm_prompt
        self.model = model
        self.openai_api_key = openai_api_key or os.getenv("OPENAI_API_KEY")
        
        
        if not self.openai_api_key:
            logger.warning("No OpenAI API key provided. LLM preprocessing will fail.")
        
        # Initialize OpenAI client
        self.openai_client = OpenAI(api_key=self.openai_api_key) if self.openai_api_key else None
        
    def _preprocess_query_with_llm(self, query: str) -> str:
        """Preprocess query using OpenAI LLM.
        
        Args:
            query: Original query text
            
        Returns:
            LLM-generated enhanced query
            
        Raises:
            Exception: If OpenAI API call fails
        """
        if not self.openai_client:
            logger.error("OpenAI client not initialized. Returning original query.")
            return query
        
        try:
            # Format the prompt with the query
            formatted_prompt = self.llm_prompt.format(query=query)
            
            logger.info(f"Preprocessing query with LLM: {query}")
            logger.debug(f"LLM Prompt: {formatted_prompt}")
            
            # Call OpenAI API
            response = self.openai_client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "user", "content": formatted_prompt}
                ],
                temperature=0,
                max_tokens=200
            )
            
            # Extract the response
            preprocessed_query = response.choices[0].message.content.strip()
            
            logger.info(f"LLM preprocessed query: {preprocessed_query}")
            
            return preprocessed_query
            
        except Exception as e:
            logger.error(f"Error preprocessing query with LLM: {str(e)}")
            logger.warning("Falling back to original query")
            return query
    
    def retrieve(self, query: str) -> Dict[str, Any]:
        """Query the custom knowledge base API with LLM preprocessing.
        
        Args:
            query: The question or query text
            
        Returns:
            Dict containing the response and metadata, including preprocessing info
        """
        # Log original query
        logger.info(f"=== LLM-PREPROCESSED KB RETRIEVAL ===")
        logger.info(f"Original Query: {query}")
        
        # Preprocess query with LLM
        preprocessed_query = self._preprocess_query_with_llm(query)
        
        logger.info(f"Preprocessed Query: {preprocessed_query}")
        logger.info("======================================")
        
        # Call parent's retrieve method with preprocessed query
        result = super().retrieve(preprocessed_query)
        
        # Add preprocessing metadata to the result
        result["original_query"] = query
        result["preprocessed_query"] = preprocessed_query
        result["llm_model"] = self.model
        result["source"] = "llm_preprocessed_custom_kb"
        
        return result