# Knowledge Base Comparison Project

This project provides tools for comparing AWS Kendra and AWS Bedrock Knowledge Base retrieval performance using LlamaIndex. The system supports parallel testing, comprehensive metrics calculation, and detailed reporting.

## Features

- **Parallel Testing**: Run queries across multiple knowledge bases simultaneously
- **Configurable Knowledge Bases**: Support for multiple Bedrock and Kendra instances
- **Comprehensive Metrics**: Calculate accuracy, latency, and retrieval quality metrics
- **Detailed Reporting**: Generate CSV, JSON, and summary reports
- **Robust Error Handling**: Timeout management and graceful error recovery
- **Flexible Configuration**: Environment variables, JSON config files, or CLI options

## Project Structure

```
kb_comp/
├── src/
│   ├── parallel_kb_tester.py    # Main parallel testing framework
│   ├── knowledge_bases.py       # KB interface implementations  
│   ├── aws_utils.py             # AWS authentication utilities
│   ├── evaluation.py            # Evaluation metrics
│   └── config.py               # Configuration management
├── data/
│   ├── questions_about_docs.csv # Test questions dataset
│   └── *.csv                   # Additional test datasets
├── notebooks/
│   └── knowledge_base_testing.ipynb # Original notebook implementation
├── results/                    # Output directory for test results
├── run_kb_testing.py          # CLI script for running tests
├── requirements.txt           # Python dependencies
├── env_example.txt           # Environment configuration template
└── README.md                 # This file
```

## Quick Start

### 1. Setup Environment

Install dependencies:
```bash
# Using uv (recommended)
uv pip install -r requirements.txt

# Or using pip
pip install -r requirements.txt
```

### 2. Configure AWS Access

Copy the example environment file and configure your AWS settings:
```bash
cp env_example.txt .env
# Edit .env with your AWS credentials and knowledge base IDs
```

Required environment variables:
- `AWS_BEDROCK_KB_ID`: Your Bedrock Knowledge Base ID
- `AWS_KENDRA_INDEX_ID`: Your Kendra Index ID  
- `BEDROCK_ROLE_ARN`: AWS role with Bedrock access
- `KENDRA_ROLE_ARN`: AWS role with Kendra access

### 3. Run Basic Testing

```bash
# Run with default configuration
python run_kb_testing.py

# Run with custom test data
python run_kb_testing.py --test-data data/my_questions.csv

# Run with debug logging
python run_kb_testing.py --log-level DEBUG
```

## Configuration Options

### Environment Variables

Create a `.env` file based on `env_example.txt`:

```bash
# Required
AWS_BEDROCK_KB_ID=your_bedrock_kb_id
AWS_KENDRA_INDEX_ID=your_kendra_index_id
BEDROCK_ROLE_ARN=arn:aws:iam::account:role/bedrock-role
KENDRA_ROLE_ARN=arn:aws:iam::account:role/kendra-role

# Optional
AWS_DEFAULT_REGION=us-east-1
LOG_LEVEL=INFO
MAX_WORKERS=2
QUERY_TIMEOUT=30
```

### JSON Configuration

Create a custom configuration file:

```bash
# Generate a sample config
python run_kb_testing.py --create-sample-config config.json

# Edit config.json to customize settings
# Run with custom config
python run_kb_testing.py --config config.json
```

Example JSON configuration:
```json
{
  "knowledge_bases": [
    {
      "name": "bedrock_kb",
      "kb_type": "bedrock",
      "role_arn": "arn:aws:iam::account:role/bedrock-role",
      "knowledge_base_id": "YOUR_KB_ID",
      "region": "us-east-1",
      "use_llama_index": true,
      "retrieval_config": {
        "number_of_results": 4,
        "search_type": "HYBRID"
      }
    }
  ],
  "test_data_path": "data/questions_about_docs.csv",
  "output_dir": "results",
  "max_workers": 2,
  "timeout_seconds": 30,
  "log_level": "INFO"
}
```

## CLI Usage

### Basic Commands

```bash
# Run with environment variables
python run_kb_testing.py

# Use custom configuration file  
python run_kb_testing.py --config my_config.json

# Override specific settings
python run_kb_testing.py --max-workers 4 --timeout 60

# Custom test data and output
python run_kb_testing.py \
  --test-data data/custom_questions.csv \
  --output results_experiment_1
```

### Advanced Options

```bash
# Generate sample configuration
python run_kb_testing.py --create-sample-config sample_config.json

# Debug mode with verbose logging
python run_kb_testing.py --log-level DEBUG

# Use custom environment file
python run_kb_testing.py --env-file production.env

# Full customization example
python run_kb_testing.py \
  --config experiments/config.json \
  --test-data data/expert_questions.csv \
  --output results/experiment_$(date +%Y%m%d) \
  --max-workers 3 \
  --timeout 45 \
  --log-level INFO
```

## Test Data Format

Test data should be in CSV format with the following columns:

| Column | Description | Required |
|--------|-------------|----------|
| Question | The question to ask both KBs | Yes |
| URL | Expected relevant URL for accuracy calculation | No |
| Answer | Expected answer (for future semantic evaluation) | No |

Example CSV:
```csv
URL,Question,Answer
https://example.com/doc1,How do I configure API keys?,You configure API keys in the settings panel...
https://example.com/doc2,What are the rate limits?,The rate limits are 100 requests per minute...
```

## Output Reports

The system generates comprehensive reports in the specified output directory:

### 1. Individual Results (`individual_results_TIMESTAMP.csv`)
Detailed results for each query:
- `timestamp`: When the query was executed
- `question`: The question asked
- `kb_name`: Knowledge base instance name
- `kb_type`: bedrock or kendra
- `success`: Whether the query succeeded
- `latency`: Query execution time in seconds
- `num_results`: Number of results returned
- `retrieved_urls`: URLs found in results (semicolon-separated)
- `error_message`: Error details if query failed

### 2. Summary Statistics (`summary_stats_TIMESTAMP.json`)
Aggregated metrics per knowledge base:
```json
{
  "bedrock_kb": {
    "total_queries": 95,
    "successful_queries": 95,
    "success_rate": 1.0,
    "avg_latency": 1.234,
    "min_latency": 0.567,
    "max_latency": 3.456,
    "avg_results_returned": 4.0
  }
}
```

### 3. Comparison Analysis (`comparison_analysis_TIMESTAMP.csv`)
Side-by-side comparison for each question:
- `question`: The question
- `expected_url`: Expected relevant URL
- `{kb_name}_accuracy`: Binary accuracy score (1 if URL found, 0 otherwise)
- `{kb_name}_latency`: Query latency for this KB
- `{kb_name}_result_count`: Number of results returned

### 4. Detailed Report (`detailed_report_TIMESTAMP.json`)
Complete data dump including:
- Configuration used
- Execution summary
- All individual results
- Raw response data (if enabled)

### 5. Log File (`kb_testing_TIMESTAMP.log`)
Detailed execution log with timestamps, errors, and debug information.

## Performance Considerations

### Parallel Execution
- **max_workers**: Controls parallelism level (default: 2)
  - Higher values = faster execution but more API load
  - Consider AWS API rate limits when setting this
  - Recommended: 2-4 for production, 1 for debugging

### Timeouts
- **timeout_seconds**: Individual query timeout (default: 30)
  - Prevents hanging on slow queries
  - Adjust based on your KB complexity and network latency

### API Rate Limits
- The system respects AWS API limits automatically
- Monitor CloudWatch for throttling if you encounter issues
- Consider reducing `max_workers` if you hit rate limits

## Metrics Explained

### Accuracy Metrics
- **Binary Accuracy**: 1 if expected URL is in top results, 0 otherwise
- **Success Rate**: Percentage of queries that completed without error

### Performance Metrics  
- **Latency**: End-to-end query execution time
- **Result Count**: Number of documents/snippets returned
- **Throughput**: Queries per second (calculated from total execution time)

### Quality Metrics (Future Enhancement)
- Semantic similarity between expected and retrieved content
- Relevance scoring based on content analysis
- Ranking quality assessment

## Troubleshooting

### Common Issues

**Error: No valid knowledge base configurations found**
- Check that environment variables are set correctly
- Verify `.env` file is in the correct location
- Ensure knowledge base IDs are valid

**Error: Test data file not found**
- Verify the CSV file path is correct
- Check file permissions
- Ensure CSV has required columns

**AWS Permission Errors**
- Verify IAM roles have necessary permissions:
  - Bedrock: `bedrock:Retrieve` on knowledge base
  - Kendra: `kendra:Query` on index
- Check role trust relationships allow assumption

**Timeout Errors**
- Increase `--timeout` value
- Check network connectivity to AWS
- Verify knowledge bases are healthy

**Memory Issues with Large Datasets**
- Reduce `max_workers` to limit concurrent execution
- Set `save_individual_responses: false` in config
- Process data in smaller batches

### Debug Mode

Enable detailed logging:
```bash
python run_kb_testing.py --log-level DEBUG
```

This provides:
- Detailed AWS API calls
- Query execution timing
- Error stack traces
- Configuration validation details

## Development

### Adding New Knowledge Base Types

1. Create a new class inheriting from `BaseKnowledgeBase`
2. Implement the `retrieve` method
3. Add configuration support in `KnowledgeBaseConfig`
4. Update the initialization logic in `ParallelKBTester`

### Adding New Metrics

1. Extend `ComparisonMetrics` dataclass
2. Add calculation logic in `_process_question_parallel`
3. Update report generation methods
4. Add to summary statistics

### Running Tests

```bash
# Run with a small subset for testing
python run_kb_testing.py \
  --test-data data/sample_questions.csv \
  --max-workers 1 \
  --log-level DEBUG \
  --output test_results
```
