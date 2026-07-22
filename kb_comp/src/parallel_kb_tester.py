"""
Parallel Knowledge Base Testing Script

This script implements efficient parallel testing of multiple knowledge bases
(Bedrock and Kendra) with configurable instances, detailed logging, and comprehensive
retrieval quality metrics calculation.
"""

import asyncio
import time
import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, Union
import pandas as pd
from pydantic import BaseModel, Field
import boto3

from .aws_utils import get_assumed_role_session
from .knowledge_bases import BedrockKnowledgeBase, KendraKnowledgeBase, CustomKnowledgeBase, LLMPreprocessedCustomKnowledgeBase, AIAKnowledgeBase, RetrievalConfig


class KnowledgeBaseConfig(BaseModel):
    """Configuration for a knowledge base instance."""
    name: str = Field(..., description="Unique name for this KB instance")
    kb_type: str = Field(..., description="Type: 'bedrock', 'kendra', 'custom', or 'llm_preprocessed_custom'")
    role_arn: Optional[str] = Field(None, description="AWS role ARN for this KB (not needed for custom)")
    knowledge_base_id: Optional[str] = Field(None, description="KB/Index ID (not needed for custom)")
    region: str = Field(default="us-east-1", description="AWS region")
    use_llama_index: bool = Field(default=True, description="Use LlamaIndex for retrieval")
    s3_source: bool = Field(default=True, description="Whether KB uses S3 source")
    
    # Custom KB specific fields
    base_url: Optional[str] = Field(None, description="Base URL for custom KB API")
    api_key: Optional[str] = Field(None, description="API key for custom KB")

    # AIA KB specific fields
    knowledge_ids: Optional[List[str]] = Field(None, description="AIA knowledge IDs")
    account_sid: Optional[str] = Field(None, description="Twilio Account SID")
    auth_token: Optional[str] = Field(None, description="Twilio Auth Token")

    retrieval_config: Dict[str, Any] = Field(
        default_factory=lambda: {
            "number_of_results": 4,
            "search_type": "HYBRID"
        },
        description="Retrieval configuration parameters"
    )


class TestConfig(BaseModel):
    """Configuration for the testing process."""
    knowledge_bases: List[KnowledgeBaseConfig] = Field(..., description="List of KB configurations")
    test_data_path: str = Field(..., description="Path to CSV file with test questions")
    output_dir: str = Field(default="results", description="Output directory for results")
    max_workers: int = Field(default=4, description="Maximum number of parallel workers")
    timeout_seconds: int = Field(default=30, description="Timeout for individual queries")
    log_level: str = Field(default="INFO", description="Logging level")
    save_individual_responses: bool = Field(default=True, description="Save individual KB responses")
    calculate_advanced_metrics: bool = Field(default=True, description="Calculate advanced retrieval metrics")
    input_type: str = Field(default="docs", description="Type of input data: 'docs' or 'support_docs'")


@dataclass
class QueryResult:
    """Individual query result with metrics."""
    question: str
    kb_name: str
    kb_type: str
    success: bool
    latency: float
    num_results: int
    error_message: Optional[str] = None
    retrieved_urls: List[str] = field(default_factory=list)
    response_data: Optional[Dict[str, Any]] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class ComparisonMetrics:
    """Metrics comparing KB performance on a question."""
    question: str
    expected_url: Optional[str] = None
    expected_answer: Optional[str] = None
    kb_results: Dict[str, QueryResult] = field(default_factory=dict)
    
    # Accuracy metrics (if expected URL provided)
    accuracy_scores: Dict[str, float] = field(default_factory=dict)
    
    # Performance metrics
    latency_comparison: Dict[str, float] = field(default_factory=dict)
    result_count_comparison: Dict[str, int] = field(default_factory=dict)


class ParallelKBTester:
    """
    Parallel knowledge base testing system with comprehensive metrics.
    
    This class manages multiple knowledge base instances, runs queries in parallel,
    tracks detailed performance metrics, and generates comprehensive reports.
    """
    
    def __init__(self, config: TestConfig):
        """
        Initialize the parallel KB tester.
        
        Args:
            config: Configuration object with KB settings and test parameters
        """
        self.config = config
        self.knowledge_bases: Dict[str, Union[BedrockKnowledgeBase, KendraKnowledgeBase, CustomKnowledgeBase, AIAKnowledgeBase]] = {}
        self.test_data: List[Dict[str, Any]] = []
        self.results: List[QueryResult] = []
        self.comparison_metrics: List[ComparisonMetrics] = []
        
        # Setup output directory first (needed for logging)
        self.output_dir = Path(config.output_dir)
        self.output_dir.mkdir(exist_ok=True)
        
        # Setup logging
        self._setup_logging()
        
        # Initialize knowledge bases
        self._initialize_knowledge_bases()
        
        # Load test data
        self._load_test_data()
    
    def _setup_logging(self) -> None:
        """Setup comprehensive logging configuration."""
        log_level = getattr(logging, self.config.log_level.upper())
        
        # Create formatter
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        
        # Setup file handler
        log_file = self.output_dir / f"kb_testing_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        file_handler = logging.FileHandler(log_file)
        file_handler.setFormatter(formatter)
        file_handler.setLevel(log_level)
        
        # Setup console handler
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(log_level)
        
        # Configure root logger to capture logs from all modules
        # Reason: ThreadPoolExecutor workers need root logger configured to propagate logs
        root_logger = logging.getLogger()
        root_logger.setLevel(log_level)
        root_logger.addHandler(file_handler)
        root_logger.addHandler(console_handler)
        
        # Also configure this module's logger
        self.logger = logging.getLogger(__name__)
        self.logger.setLevel(log_level)
        
        self.logger.info("Parallel KB Tester initialized")
    
    def _initialize_knowledge_bases(self) -> None:
        """Initialize all configured knowledge base instances."""
        self.logger.info(f"Initializing {len(self.config.knowledge_bases)} knowledge bases")
        
        for kb_config in self.config.knowledge_bases:
            try:
                self.logger.info(f"Initializing {kb_config.name} ({kb_config.kb_type})...")
                
                # Create retrieval config
                retrieval_config = RetrievalConfig(**kb_config.retrieval_config)
                
                # Initialize appropriate KB type
                if kb_config.kb_type.lower() == "bedrock":
                    # Get AWS session with assumed role
                    session = get_assumed_role_session(kb_config.role_arn) if kb_config.role_arn else boto3.Session()
                    client = session.client('bedrock-agent-runtime', region_name=kb_config.region)
                    kb_instance = BedrockKnowledgeBase(
                        client=client,
                        knowledge_base_id=kb_config.knowledge_base_id,
                        use_llama_index=kb_config.use_llama_index,
                        retrieval_config=retrieval_config,
                        s3_source=kb_config.s3_source
                    )
                elif kb_config.kb_type.lower() == "kendra":
                    # Get AWS session with assumed role
                    session = get_assumed_role_session(kb_config.role_arn) if kb_config.role_arn else boto3.Session()
                    from botocore.config import Config

                    kendra_client_config = Config(
                        retries={
                            'max_attempts': 10,  # Increase from default 5
                            'mode': 'adaptive'   # Use adaptive retry mode
                        }
                    )
                    client = session.client('kendra', region_name=kb_config.region, config=kendra_client_config)
                    kb_instance = KendraKnowledgeBase(
                        client=client,
                        knowledge_base_id=kb_config.knowledge_base_id,
                        use_llama_index=kb_config.use_llama_index,
                        retrieval_config=retrieval_config,
                        s3_source=kb_config.s3_source
                    )
                elif kb_config.kb_type.lower() == "custom":
                    # Custom KB doesn't need AWS session or credentials
                    kb_instance = CustomKnowledgeBase(
                        base_url=kb_config.base_url or "http://0.0.0.0:8000",
                        api_key=kb_config.api_key,
                        retrieval_config=retrieval_config
                    )
                elif kb_config.kb_type.lower() == "llm_preprocessed_custom":
                    # LLM-preprocessed custom KB with query enhancement
                    kb_instance = LLMPreprocessedCustomKnowledgeBase(
                        base_url=kb_config.base_url or "http://0.0.0.0:8000",
                        api_key=kb_config.api_key,
                        retrieval_config=retrieval_config
                    )
                elif kb_config.kb_type.lower() == "aia":
                    # AIA KB using Twilio Knowledge Search API
                    kb_instance = AIAKnowledgeBase(
                        knowledge_ids=kb_config.knowledge_ids,
                        base_url=kb_config.base_url,
                        retrieval_config=retrieval_config,
                        account_sid=kb_config.account_sid,
                        auth_token=kb_config.auth_token
                    )
                else:
                    raise ValueError(f"Unsupported KB type: {kb_config.kb_type}")
                
                self.knowledge_bases[kb_config.name] = kb_instance
                self.logger.info(f"Successfully initialized {kb_config.name} ({kb_config.kb_type})")
                
            except Exception as e:
                self.logger.error(f"Failed to initialize {kb_config.name}: {str(e)}")
                raise
    
    def _load_test_data(self) -> None:
        """Load test questions from CSV file."""
        try:
            df = pd.read_csv(self.config.test_data_path)
            self.test_data = df.to_dict(orient='records')
            self.logger.info(f"Loaded {len(self.test_data)} test questions from {self.config.test_data_path}")
        except Exception as e:
            self.logger.error(f"Failed to load test data: {str(e)}")
            raise
    
    def _extract_urls_from_response(self, response: Dict[str, Any]) -> List[str]:
        """
        Extract URLs from KB response.
        
        Args:
            response: Response from knowledge base
            
        Returns:
            List of URLs found in the response
        """
        urls = []
        
        try:
            if 'results' in response:
                # LlamaIndex format
                for result in response['results']:
                    if 'url' in result:
                        urls.append(result['url'])
                    elif 'metadata' in result and 'url' in result['metadata']:
                        urls.append(result['metadata']['url'])
                    elif 'text' in result:
                        # Try to parse JSON from text
                        try:
                            text_data = json.loads(result['text'])
                            if 'url' in text_data:
                                urls.append(text_data['url'])
                        except (json.JSONDecodeError, TypeError):
                            pass
        except Exception as e:
            self.logger.warning(f"Error extracting URLs from response: {str(e)}")
        
        return urls
    
    def _query_single_kb(self, kb_name: str, question: str) -> QueryResult:
        """
        Query a single knowledge base with timeout and error handling.
        
        Args:
            kb_name: Name of the knowledge base
            question: Question to ask
            
        Returns:
            QueryResult with metrics and response data
        """
        kb = self.knowledge_bases[kb_name]
        kb_type = kb.__class__.__name__.lower().replace('knowledgebase', '')
        
        start_time = time.time()
        
        try:
            # Execute query with timeout
            response = kb.retrieve(question)
            latency = time.time() - start_time
            
            # Check if response contains an error (for Custom KB API errors)
            if response.get('error'):
                # Treat API errors as failures
                error_msg = response.get('error', 'Unknown API error')
                self.logger.error(f"API error for {kb_name}: {error_msg}")
                
                return QueryResult(
                    question=question,
                    kb_name=kb_name,
                    kb_type=kb_type,
                    success=False,
                    latency=latency,
                    num_results=0,
                    error_message=error_msg,
                    response_data=response if self.config.save_individual_responses else None
                )
            
            # Extract metrics
            urls = self._extract_urls_from_response(response)
            num_results = len(response.get('results', []))
            
            result = QueryResult(
                question=question,
                kb_name=kb_name,
                kb_type=kb_type,
                success=True,
                latency=latency,
                num_results=num_results,
                retrieved_urls=urls,
                response_data=response if self.config.save_individual_responses else None
            )
            
            self.logger.debug(f"{kb_name} query completed in {latency:.3f}s, {num_results} results")
            return result
            
        except Exception as e:
            latency = time.time() - start_time
            self.logger.error(f"Error querying {kb_name}: {str(e)}")
            
            return QueryResult(
                question=question,
                kb_name=kb_name,
                kb_type=kb_type,
                success=False,
                latency=latency,
                num_results=0,
                error_message=str(e)
            )
    
    def _normalize_url(self, url: str) -> str:
        # Handle common URL variations
        url = url.replace('https://www.twilio.com/', 'https://twilio.com/')
        url = url.replace('http://www.twilio.com/', 'https://twilio.com/')
        url = url.replace('http://twilio.com/', 'https://twilio.com/')

        # Handle Twilio Help Center URL variations
        url = url.replace('https://help.twilio.com/hc/en-us/articles/', 'https://help.twilio.com/articles/')
        url = url.replace('https://help.twilio.com/hc/articles/', 'https://help.twilio.com/articles/')

        return url
    def _process_question_parallel(self, question_data: Dict[str, Any]) -> ComparisonMetrics:
        """
        Process a single question across all knowledge bases in parallel.
        
        Args:
            question_data: Dictionary containing question and expected results
            
        Returns:
            ComparisonMetrics with results from all KBs
        """
        question = question_data['question']
        expected_url = question_data.get('url').strip()
        expected_answer = question_data.get('answer')
        
        self.logger.info(f"Processing question: {question[:100]}...")
        
        # Execute queries in parallel
        with ThreadPoolExecutor(max_workers=len(self.knowledge_bases)) as executor:
            # Submit all queries
            future_to_kb = {
                executor.submit(self._query_single_kb, kb_name, question): kb_name
                for kb_name in self.knowledge_bases.keys()
            }
            
            # Collect results
            kb_results = {}
            for future in as_completed(future_to_kb, timeout=self.config.timeout_seconds):
                kb_name = future_to_kb[future]
                try:
                    result = future.result()
                    kb_results[kb_name] = result
                    self.results.append(result)
                except Exception as e:
                    self.logger.error(f"Unexpected error for {kb_name}: {str(e)}")
                    # Create error result
                    error_result = QueryResult(
                        question=question,
                        kb_name=kb_name,
                        kb_type="unknown",
                        success=False,
                        latency=0.0,
                        num_results=0,
                        error_message=str(e)
                    )
                    kb_results[kb_name] = error_result
                    self.results.append(error_result)
        
        # Calculate comparison metrics
        metrics = ComparisonMetrics(
            question=question,
            expected_url=expected_url,
            expected_answer=expected_answer,
            kb_results=kb_results
        )
        
        # Calculate accuracy scores if expected URL is provided
        if expected_url:
            for kb_name, result in kb_results.items():
                if result.success:
                    if self.config.input_type == "docs":
                        # Binary accuracy: 1 if any retrieved URL starts with expected URL, 0 otherwise
                        normalized_expected = self._normalize_url(expected_url)
                        accuracy = 1.0 if any(self._normalize_url(u).startswith(normalized_expected) for u in result.retrieved_urls) else 0.0
                        metrics.accuracy_scores[kb_name] = accuracy
                    elif self.config.input_type == "support_docs":
                        doc_id = expected_url.split('/')[-1]
                        accuracy = 1.0 if any(doc_id in url for url in result.retrieved_urls) else 0.0
                        metrics.accuracy_scores[kb_name] = accuracy
        
        # Calculate performance comparisons
        for kb_name, result in kb_results.items():
            if result.success:
                metrics.latency_comparison[kb_name] = result.latency
                metrics.result_count_comparison[kb_name] = result.num_results
        
        return metrics
    
    def run_evaluation(self) -> None:
        """Run the complete evaluation across all test questions and knowledge bases."""
        self.logger.info(f"Starting evaluation with {len(self.test_data)} questions and {len(self.knowledge_bases)} KBs")
        
        start_time = time.time()
        
        # Process questions with limited parallelism to avoid overwhelming the APIs
        with ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
            # Submit all question processing tasks
            future_to_question = {
                executor.submit(self._process_question_parallel, question_data): question_data
                for question_data in self.test_data
            }
            
            # Collect results with progress tracking
            completed_count = 0
            for future in as_completed(future_to_question):
                question_data = future_to_question[future]
                try:
                    comparison_metrics = future.result()
                    self.comparison_metrics.append(comparison_metrics)
                    completed_count += 1
                    
                    if completed_count % 10 == 0:  # Progress every 10 questions
                        self.logger.info(f"Completed {completed_count}/{len(self.test_data)} questions")
                        
                except Exception as e:
                    self.logger.error(f"Error processing question '{question_data.get('Question', 'Unknown')}': {str(e)}")
        
        total_time = time.time() - start_time
        self.logger.info(f"Evaluation completed in {total_time:.2f} seconds")
        
        # Generate and save reports
        self._generate_reports()
    
    def _generate_reports(self) -> None:
        """Generate comprehensive evaluation reports."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # 1. Individual results CSV
        self._save_individual_results(f"individual_results_{timestamp}.csv")
        
        # 2. Summary statistics
        self._save_summary_statistics(f"summary_stats_{timestamp}.json")
        
        # 3. Comparison analysis
        self._save_comparison_analysis(f"comparison_analysis_{timestamp}.csv")
        
        # 4. Detailed JSON report
        self._save_detailed_report(f"detailed_report_{timestamp}.json")
        
        self.logger.info(f"Reports saved to {self.output_dir}")
    
    def _save_individual_results(self, filename: str) -> None:
        """Save individual query results to CSV."""
        results_data = []
        for result in self.results:
            results_data.append({
                'timestamp': result.timestamp,
                'question': result.question,
                'kb_name': result.kb_name,
                'kb_type': result.kb_type,
                'success': result.success,
                'latency': result.latency,
                'num_results': result.num_results,
                'retrieved_urls': '; '.join(result.retrieved_urls),
                'error_message': result.error_message
            })
        
        df = pd.DataFrame(results_data)
        df.to_csv(self.output_dir / filename, index=False)
        self.logger.info(f"Individual results saved to {filename}")
    
    def _save_summary_statistics(self, filename: str) -> None:
        """Save summary statistics to JSON."""
        stats = {}
        
        for kb_name in self.knowledge_bases.keys():
            kb_results = [r for r in self.results if r.kb_name == kb_name]
            successful_results = [r for r in kb_results if r.success]
            
            if successful_results:
                latencies = [r.latency for r in successful_results]
                result_counts = [r.num_results for r in successful_results]
                
                stats[kb_name] = {
                    'total_queries': len(kb_results),
                    'successful_queries': len(successful_results),
                    'success_rate': len(successful_results) / len(kb_results),
                    'avg_latency': sum(latencies) / len(latencies),
                    'min_latency': min(latencies),
                    'max_latency': max(latencies),
                    'avg_results_returned': sum(result_counts) / len(result_counts),
                    'min_results_returned': min(result_counts),
                    'max_results_returned': max(result_counts)
                }
            else:
                stats[kb_name] = {
                    'total_queries': len(kb_results),
                    'successful_queries': 0,
                    'success_rate': 0.0
                }
        
        with open(self.output_dir / filename, 'w') as f:
            json.dump(stats, f, indent=2)
        
        self.logger.info(f"Summary statistics saved to {filename}")
    
    def _save_comparison_analysis(self, filename: str) -> None:
        """Save comparison analysis to CSV."""
        comparison_data = []
        
        for metrics in self.comparison_metrics:
            row = {
                'question': metrics.question,
                'expected_url': metrics.expected_url
            }
            
            # Add accuracy scores
            for kb_name, score in metrics.accuracy_scores.items():
                row[f'{kb_name}_accuracy'] = score
            
            # Add latency comparisons
            for kb_name, latency in metrics.latency_comparison.items():
                row[f'{kb_name}_latency'] = latency
            
            # Add result count comparisons
            for kb_name, count in metrics.result_count_comparison.items():
                row[f'{kb_name}_result_count'] = count
            
            comparison_data.append(row)
        
        df = pd.DataFrame(comparison_data)
        df.to_csv(self.output_dir / filename, index=False)
        self.logger.info(f"Comparison analysis saved to {filename}")
    
    def _save_detailed_report(self, filename: str) -> None:
        """Save detailed report with all data to JSON."""
        report = {
            'config': self.config.dict(),
            'execution_summary': {
                'total_questions': len(self.test_data),
                'total_kb_instances': len(self.knowledge_bases),
                'total_queries_executed': len(self.results),
                'timestamp': datetime.now().isoformat()
            },
            'knowledge_bases': list(self.knowledge_bases.keys()),
            'individual_results': [
                {
                    'timestamp': r.timestamp,
                    'question': r.question,
                    'kb_name': r.kb_name,
                    'kb_type': r.kb_type,
                    'success': r.success,
                    'latency': r.latency,
                    'num_results': r.num_results,
                    'retrieved_urls': r.retrieved_urls,
                    'error_message': r.error_message,
                    'response_data': r.response_data
                }
                for r in self.results
            ]
        }
        
        with open(self.output_dir / filename, 'w') as f:
            json.dump(report, f, indent=2)
        
        self.logger.info(f"Detailed report saved to {filename}")
    
    def get_quick_summary(self) -> Dict[str, Any]:
        """
        Get a quick summary of results for immediate review.
        
        Returns:
            Dictionary with key metrics for each KB
        """
        summary = {}
        
        for kb_name in self.knowledge_bases.keys():
            kb_results = [r for r in self.results if r.kb_name == kb_name]
            successful_results = [r for r in kb_results if r.success]
            
            # Calculate accuracy if we have expected URLs
            accuracy_scores = []
            for metrics in self.comparison_metrics:
                if kb_name in metrics.accuracy_scores:
                    accuracy_scores.append(metrics.accuracy_scores[kb_name])
            
            summary[kb_name] = {
                'success_rate': len(successful_results) / len(kb_results) if kb_results else 0,
                'avg_latency': sum(r.latency for r in successful_results) / len(successful_results) if successful_results else 0,
                'avg_accuracy': sum(accuracy_scores) / len(accuracy_scores) if accuracy_scores else None,
                'total_queries': len(kb_results)
            }
        
        return summary


def create_config_from_env() -> TestConfig:
    """
    Create TestConfig from environment variables and default settings.
    
    This function provides a convenient way to set up the configuration
    using environment variables commonly used in the project.
    
    Returns:
        TestConfig instance ready for use
    """
    import os
    
    # Default KB configurations based on the notebook
    kb_configs = [
        KnowledgeBaseConfig(
            name="bedrock_kb",
            kb_type="bedrock",
            role_arn=os.getenv('BEDROCK_ROLE_ARN', 'arn:aws:iam::427976259634:role/zbadash-kb-os-role'),
            knowledge_base_id=os.getenv('AWS_BEDROCK_KB_ID', 'YOUR_BEDROCK_KB_ID_HERE'),
            region="us-east-1",
            use_llama_index=True,
            s3_source=True
        ),
        KnowledgeBaseConfig(
            name="kendra_kb",
            kb_type="kendra", 
            role_arn=os.getenv('KENDRA_ROLE_ARN', 'arn:aws:iam::427976259634:role/service-role/AmazonKendra-us-east-1-zbadash-kb-poc'),
            knowledge_base_id=os.getenv('AWS_KENDRA_INDEX_ID', 'YOUR_KENDRA_INDEX_ID_HERE'),
            region="us-east-1",
            use_llama_index=True,
            s3_source=False
        ),
        KnowledgeBaseConfig(
            name="kendra_kb2",
            kb_type="kendra",
            role_arn=os.getenv('KENDRA_ROLE_ARN', 'arn:aws:iam::427976259634:role/service-role/AmazonKendra-us-east-1-zbadash-kb-poc'),
            knowledge_base_id=os.getenv('AWS_KENDRA_INDEX_ID2', 'YOUR_SECOND_KENDRA_INDEX_ID_HERE'),
            region="us-east-1",
            use_llama_index=True,
            s3_source=True
        )
    ]
    
    # For sample config generation, include all KBs with placeholder values
    # For actual usage, filter out any KBs with missing IDs
    if os.getenv('AWS_BEDROCK_KB_ID') or os.getenv('AWS_KENDRA_INDEX_ID') or os.getenv('AWS_KENDRA_INDEX_ID2'):
        # Real usage - filter out KBs with placeholder values
        valid_kb_configs = [
            kb for kb in kb_configs 
            if kb.knowledge_base_id and not kb.knowledge_base_id.startswith('YOUR_')
        ]
    else:
        # Sample config generation - include all with placeholders
        valid_kb_configs = kb_configs
    
    return TestConfig(
        knowledge_bases=valid_kb_configs,
        test_data_path="data/questions_about_docs.csv",
        output_dir="results",
        max_workers=2,  # Conservative to avoid API rate limits
        timeout_seconds=30,
        log_level="INFO",
        save_individual_responses=True,
        calculate_advanced_metrics=True
    ) 