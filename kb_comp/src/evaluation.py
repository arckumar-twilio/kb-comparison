"""Evaluation utilities for comparing knowledge base performance."""
from typing import List, Dict, Any
import pandas as pd
from datetime import datetime
from pathlib import Path
import json
from .config import config
from .knowledge_bases import BaseKnowledgeBase

class EvaluationMetrics:
    """Calculate and store evaluation metrics for knowledge base comparisons."""
    
    def __init__(self):
        self.results: List[Dict[str, Any]] = []
    
    def add_result(
        self,
        question: str,
        kb_name: str,
        response: Dict[str, Any],
        latency: float
    ):
        """Add a query result to the evaluation.
        
        Args:
            question: The question that was asked
            kb_name: Name of the knowledge base (kendra/bedrock)
            response: The response from the knowledge base
            latency: Query latency in seconds
        """
        result = {
            "timestamp": datetime.now().isoformat(),
            "question": question,
            "kb_name": kb_name,
            "num_documents": len(response.get("documents", [])),
            "latency": latency,
            "response": response
        }
        self.results.append(result)
    
    def save_results(self, filename: str = None):
        """Save evaluation results to file.
        
        Args:
            filename: Optional custom filename, defaults to timestamp-based name
        """
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"evaluation_results_{timestamp}.json"
            
        output_path = config.results_dir / filename
        
        with open(output_path, "w") as f:
            json.dump(self.results, f, indent=2)
            
        # Also save a CSV with basic metrics
        df = pd.DataFrame([
            {
                "timestamp": r["timestamp"],
                "question": r["question"],
                "kb_name": r["kb_name"],
                "num_documents": r["num_documents"],
                "latency": r["latency"]
            }
            for r in self.results
        ])
        
        csv_path = output_path.with_suffix(".csv")
        df.to_csv(csv_path, index=False)
    
    def get_summary_stats(self) -> Dict[str, Any]:
        """Calculate summary statistics for the evaluation results.
        
        Returns:
            Dict containing various summary metrics
        """
        df = pd.DataFrame(self.results)
        
        summary = {}
        for kb_name in df["kb_name"].unique():
            kb_data = df[df["kb_name"] == kb_name]
            summary[kb_name] = {
                "total_queries": len(kb_data),
                "avg_latency": kb_data["latency"].mean(),
                "avg_num_documents": kb_data["num_documents"].mean(),
                "min_latency": kb_data["latency"].min(),
                "max_latency": kb_data["latency"].max()
            }
            
        return summary

class Evaluator:
    """Run evaluation comparisons between knowledge bases."""
    
    def __init__(self, knowledge_bases: List[BaseKnowledgeBase]):
        """Initialize with list of knowledge bases to compare.
        
        Args:
            knowledge_bases: List of knowledge base instances to evaluate
        """
        self.knowledge_bases = knowledge_bases
        self.metrics = EvaluationMetrics()
    
    def evaluate_question(self, question: str):
        """Evaluate a single question across all knowledge bases.
        
        Args:
            question: The question to evaluate
        """
        import time
        
        for kb in self.knowledge_bases:
            kb_name = kb.__class__.__name__.lower()
            
            # Time the query
            start_time = time.time()
            try:
                response = kb.query(question)
                latency = time.time() - start_time
                
                self.metrics.add_result(
                    question=question,
                    kb_name=kb_name,
                    response=response,
                    latency=latency
                )
            except Exception as e:
                print(f"Error querying {kb_name}: {str(e)}")
    
    def evaluate_questions(self, questions: List[str]):
        """Evaluate a list of questions across all knowledge bases.
        
        Args:
            questions: List of questions to evaluate
        """
        for question in questions:
            self.evaluate_question(question)
            
        # Save results after completing all evaluations
        self.metrics.save_results()
        
        # Print summary statistics
        print("\nEvaluation Summary:")
        print(json.dumps(self.metrics.get_summary_stats(), indent=2)) 