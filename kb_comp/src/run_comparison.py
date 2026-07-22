"""Script to run comparison between AWS Kendra and Bedrock Knowledge Base."""
import argparse
from typing import List
from pathlib import Path
import json

from .knowledge_bases import KendraKnowledgeBase, BedrockKnowledgeBase
from .evaluation import Evaluator
from .config import config

def load_questions(questions_file: Path) -> List[str]:
    """Load evaluation questions from a JSON file.
    
    Args:
        questions_file: Path to JSON file containing questions
        
    Returns:
        List of questions to evaluate
    """
    with open(questions_file) as f:
        data = json.load(f)
    return data["questions"]

def main():
    parser = argparse.ArgumentParser(
        description="Compare AWS Kendra and Bedrock Knowledge Base"
    )
    parser.add_argument(
        "--questions",
        type=Path,
        help="Path to JSON file containing evaluation questions",
        required=True
    )
    args = parser.parse_args()
    
    # Initialize knowledge bases
    knowledge_bases = []
    
    try:
        kendra_kb = KendraKnowledgeBase()
        knowledge_bases.append(kendra_kb)
        print("Successfully initialized Kendra knowledge base")
    except Exception as e:
        print(f"Error initializing Kendra: {str(e)}")
    
    try:
        bedrock_kb = BedrockKnowledgeBase()
        knowledge_bases.append(bedrock_kb)
        print("Successfully initialized Bedrock knowledge base")
    except Exception as e:
        print(f"Error initializing Bedrock: {str(e)}")
    
    if not knowledge_bases:
        raise ValueError("No knowledge bases could be initialized")
    
    # Load questions
    questions = load_questions(args.questions)
    print(f"Loaded {len(questions)} questions for evaluation")
    
    # Run evaluation
    evaluator = Evaluator(knowledge_bases)
    evaluator.evaluate_questions(questions)

if __name__ == "__main__":
    main() 