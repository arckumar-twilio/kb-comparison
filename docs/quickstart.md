# Quick Start Guide: End-to-End Testing

This guide walks you through testing the complete workflow: from crawling a website to performing hybrid search queries.

## Prerequisites

Ensure you have:
1. Completed the AWS OpenSearch setup ([AWS Setup Guide](aws_setup.md))
2. Installed all dependencies (`uv pip install .`)
3. Created and configured your `.env` file

## Step 1: Configure Test Crawl

We'll use Twilio's documentation as a test case since it covers a wide range of APIs and use cases, with well-structured content.

1. Update your `.env` file with these test values:
```bash
# AWS OpenSearch Configuration
OPENSEARCH_HOST=your-domain-endpoint-from-aws-console
OPENSEARCH_PORT=443
AWS_REGION=your-region

# Crawler Configuration
MAX_CRAWL_DEPTH=3
CRAWL_TIMEOUT=60  # Increased timeout for larger site
BASE_URL=https://www.twilio.com/docs
OPENSEARCH_INDEX=twilio-docs

# Embedding Model Configuration
EMBEDDING_MODEL=all-MiniLM-L6-v2

# Logging
LOG_LEVEL=INFO
```

## Step 2: Run the Crawler

1. Run the main ingestion script:
```bash
python -m src.main
```

2. Watch the logs. You should see:
- Crawling progress
- Document processing
- Embedding generation
- OpenSearch indexing

The process might take several minutes due to the size of Twilio's documentation. The crawler will:
- Focus on the main documentation pages
- Extract API references, tutorials, and guides
- Skip marketing pages and non-documentation content

## Step 3: Verify Ingestion

1. Check the index exists and documents were ingested:
```bash
# Replace with your domain endpoint and credentials
curl -X GET "https://${OPENSEARCH_HOST}/${OPENSEARCH_INDEX}/_count" \
     -H 'Content-Type: application/json' \
     -u admin:your-password
```

Expected response:
```json
{
    "count": 100,  # Number will vary based on crawl depth
    "_shards": {
        "total": 1,
        "successful": 1,
        "skipped": 0,
        "failed": 0
    }
}
```

## Step 4: Test Search

1. Use the search script to test different queries:
```bash
# Basic API queries
python -m src.search "how to send SMS with Twilio"
python -m src.search "setting up WhatsApp API"

# Technical concepts
python -m src.search "handling webhook responses"
python -m src.search "implementing two-factor authentication"
```

Example output:
```
Top 5 results for query: 'how to send SMS with Twilio'

1. Score: 0.9234
Title: Send an SMS with Twilio - Python
URL: https://www.twilio.com/docs/sms/quickstart/python
Excerpt: Learn how to send SMS messages from your Python application using Twilio's SMS API...

[additional results...]
```

## Step 5: Experiment with Different Queries

Try various types of queries to test the hybrid search capabilities:

1. **Product-specific queries**:
   ```bash
   python -m src.search "Voice API configuration"
   python -m src.search "Programmable Video setup"
   python -m src.search "Conversations API features"
   ```

2. **Integration queries**:
   ```bash
   python -m src.search "integrating with Node.js"  # Will match Node.js SDK docs
   python -m src.search "using Twilio with AWS Lambda"  # Will match serverless guides
   python -m src.search "webhook security best practices"  # Will match security docs
   ```

3. **Natural language queries**:
   ```bash
   python -m src.search "how do I verify phone numbers"
   python -m src.search "what's the difference between SMS and WhatsApp APIs"
   python -m src.search "building a customer support system with Twilio"
   ```

## Step 6: Analyze Results

For each search result, you'll see:
- Relevance score (combination of keyword and semantic matching)
- Document title
- Source URL
- Content excerpt

The hybrid search combines:
- Traditional keyword matching (good for API names, error codes)
- Semantic similarity (good for concepts, use cases)

## Troubleshooting

1. **No Results**:
   - Check if documents were indexed successfully
   - Verify your OpenSearch connection
   - Try simpler queries first

2. **Poor Results**:
   - Try adjusting the query
   - Check if the content was crawled correctly
   - Verify the embedding model is working

3. **Connection Issues**:
   ```bash
   # Test OpenSearch connection
   curl -X GET "https://${OPENSEARCH_HOST}/_cluster/health" \
        -u admin:your-password
   ```

## Next Steps

1. Try with different sections of the documentation:
   - Update `BASE_URL` to focus on specific products (e.g., `https://www.twilio.com/docs/voice`)
   - Adjust `MAX_CRAWL_DEPTH` based on section size
   - Run the ingestion again

2. Tune search parameters:
   - Adjust boost values in `opensearch_client.py` (e.g., boost API reference sections)
   - Modify k-NN parameters for better semantic matching
   - Try different embedding models

3. Monitor performance:
   - Check OpenSearch CPU and memory usage
   - Monitor query latency
   - Adjust instance size if needed

4. Enhance the results:
   - Add filtering by product category
   - Implement faceted search
   - Add code snippet extraction 