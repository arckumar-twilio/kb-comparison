#!/usr/bin/env python3
"""
CLI script to run parallel knowledge base testing.

This script provides a command-line interface to configure and run
comprehensive knowledge base comparison tests.
"""

import argparse
import json
import sys
from pathlib import Path
from dotenv import load_dotenv

# Add src to path for imports
sys.path.append(str(Path(__file__).parent / "src"))

from src.parallel_kb_tester import ParallelKBTester, TestConfig, create_config_from_env


def load_config_from_file(config_path: str) -> TestConfig:
    """
    Load configuration from a JSON file.
    
    Args:
        config_path: Path to the JSON configuration file
        
    Returns:
        TestConfig instance
    """
    with open(config_path, 'r') as f:
        config_dict = json.load(f)
    
    return TestConfig(**config_dict)


def create_sample_config(output_path: str) -> None:
    """
    Create a sample configuration file.
    
    Args:
        output_path: Path where to save the sample config
    """
    # Create a sample config based on environment defaults
    config = create_config_from_env()
    
    with open(output_path, 'w') as f:
        json.dump(config.model_dump(), f, indent=2)
    
    print(f"Sample configuration saved to {output_path}")
    print("Edit this file to customize your testing setup.")


def main():
    """Main CLI function."""
    parser = argparse.ArgumentParser(
        description="Run parallel knowledge base testing and comparison",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run with environment variables (default)
  python run_kb_testing.py

  # Run with custom configuration file
  python run_kb_testing.py --config my_config.json

  # Create a sample configuration file
  python run_kb_testing.py --create-sample-config config.json

  # Run with custom test data and output directory
  python run_kb_testing.py --test-data data/my_questions.csv --output results_2024

  # Run with debug logging
  python run_kb_testing.py --log-level DEBUG
        """
    )
    
    parser.add_argument(
        '--config', '-c',
        type=str,
        help='Path to JSON configuration file'
    )
    
    parser.add_argument(
        '--create-sample-config',
        type=str,
        metavar='OUTPUT_PATH',
        help='Create a sample configuration file at the specified path'
    )
    
    parser.add_argument(
        '--test-data',
        type=str,
        help='Path to CSV file with test questions (overrides config)'
    )
    
    parser.add_argument(
        '--output', '-o',
        type=str,
        help='Output directory for results (overrides config)'
    )
    
    parser.add_argument(
        '--max-workers',
        type=int,
        help='Maximum number of parallel workers (overrides config)'
    )
    
    parser.add_argument(
        '--timeout',
        type=int,
        help='Timeout in seconds for individual queries (overrides config)'
    )
    
    parser.add_argument(
        '--log-level',
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        help='Logging level (overrides config)'
    )
    
    parser.add_argument(
        '--env-file',
        type=str,
        default='.env',
        help='Path to environment file (default: .env)'
    )
    
    args = parser.parse_args()
    
    # Handle sample config creation
    if args.create_sample_config:
        create_sample_config(args.create_sample_config)
        return
    
    # Load environment variables
    if Path(args.env_file).exists():
        load_dotenv(args.env_file)
        print(f"Loaded environment from {args.env_file}")
    else:
        print(f"Environment file {args.env_file} not found, using system environment")
    
    # Load configuration
    if args.config:
        print(f"Loading configuration from {args.config}")
        config = load_config_from_file(args.config)
    else:
        print("Using configuration from environment variables")
        config = create_config_from_env()
    
    # Apply command line overrides
    if args.test_data:
        config.test_data_path = args.test_data
    
    if args.output:
        config.output_dir = args.output
    
    if args.max_workers:
        config.max_workers = args.max_workers
    
    if args.timeout:
        config.timeout_seconds = args.timeout
    
    if args.log_level:
        config.log_level = args.log_level
    
    # Validate configuration
    if not config.knowledge_bases:
        print("ERROR: No valid knowledge base configurations found.")
        print("Make sure you have set the required environment variables:")
        print("- AWS_BEDROCK_KB_ID or AWS_KENDRA_INDEX_ID")
        print("- BEDROCK_ROLE_ARN and/or KENDRA_ROLE_ARN")
        sys.exit(1)
    
    if not Path(config.test_data_path).exists():
        print(f"ERROR: Test data file not found: {config.test_data_path}")
        sys.exit(1)
    
    # Print configuration summary
    print("\n" + "="*50)
    print("KNOWLEDGE BASE TESTING CONFIGURATION")
    print("="*50)
    print(f"Test data: {config.test_data_path}")
    print(f"Output directory: {config.output_dir}")
    print(f"Max workers: {config.max_workers}")
    print(f"Timeout: {config.timeout_seconds}s")
    print(f"Log level: {config.log_level}")
    print(f"\nKnowledge bases ({len(config.knowledge_bases)}):")
    for kb in config.knowledge_bases:
        print(f"  - {kb.name} ({kb.kb_type}): {kb.knowledge_base_id}")
    print("="*50 + "\n")
    
    try:
        # Initialize and run the tester
        print("Initializing parallel KB tester...")
        tester = ParallelKBTester(config)
        
        print("Starting evaluation...")
        tester.run_evaluation()
        
        # Print quick summary
        print("\n" + "="*50)
        print("QUICK SUMMARY")
        print("="*50)
        summary = tester.get_quick_summary()
        for kb_name, metrics in summary.items():
            print(f"\n{kb_name}:")
            print(f"  Success rate: {metrics['success_rate']:.2%}")
            print(f"  Avg latency: {metrics['avg_latency']:.3f}s")
            if metrics['avg_accuracy'] is not None:
                print(f"  Avg accuracy: {metrics['avg_accuracy']:.2%}")
            print(f"  Total queries: {metrics['total_queries']}")
        
        print(f"\nDetailed results saved to: {config.output_dir}")
        print("="*50)
        
    except KeyboardInterrupt:
        print("\nTesting interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {str(e)}")
        sys.exit(1)


if __name__ == "__main__":
    main() 