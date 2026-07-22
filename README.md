# AWS OpenSearch Hybrid Search with Crawling

This project implements a hybrid search system using AWS OpenSearch, combining traditional keyword-based search with semantic search using vector embeddings. It includes a web crawler to automatically fetch and process content from specified URLs.

## Features

- Web crawling using `crawl4ai` for efficient content extraction
- Text embedding generation using sentence transformers
- Hybrid search combining BM25 and k-NN vector search in OpenSearch
- Automatic content processing and indexing pipeline
- Clean Markdown output suitable for LLM consumption

## Quick Start

For a complete end-to-end test of the system:
1. Follow the [AWS Setup Guide](docs/aws_setup.md) to create your OpenSearch domain
2. Follow the [Quick Start Guide](docs/quickstart.md) to crawl a sample website and test search queries

## Prerequisites

- Python 3.8+
- AWS Account with OpenSearch Service domain (see [AWS Setup Guide](docs/aws_setup.md))
- AWS credentials configured locally
- `uv` package manager (faster & more reliable than pip)

## Installation

1. Install uv:
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

2. Clone the repository:
```bash
git clone <repository-url>
cd os_poc
```

3. Create and activate a virtual environment:
```bash
uv venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

4. Install dependencies (defined in pyproject.toml):
```bash
uv pip install .
```

5. Create and configure your environment file:
```bash
cp config/env.template .env
# Edit .env with your configuration values
```

The `.env` file contains the following configuration options:
```
# AWS OpenSearch Configuration
OPENSEARCH_HOST=your-opensearch-domain.region.es.amazonaws.com
OPENSEARCH_PORT=443
AWS_REGION=us-east-1

# AWS Credentials (if not using IAM role)
AWS_ACCESS_KEY_ID=your-access-key
AWS_SECRET_ACCESS_KEY=your-secret-key

# Crawler Configuration
MAX_CRAWL_DEPTH=3
CRAWL_TIMEOUT=30
BASE_URL=https://your-target-site.com
OPENSEARCH_INDEX=documents

# Embedding Model Configuration
EMBEDDING_MODEL=all-MiniLM-L6-v2

# Logging
LOG_LEVEL=INFO
```

## AWS OpenSearch Setup

Before running the application, you need to set up an AWS OpenSearch domain with the appropriate configuration for hybrid search. Follow our [detailed AWS Setup Guide](docs/aws_setup.md) which covers:

- Creating an OpenSearch domain with k-NN support
- Configuring security and access policies
- Setting up monitoring and alerts
- Cost management recommendations
- Troubleshooting common issues

## Usage

1. Run the main script to crawl and index content:
```bash
python -m src.main
```

This will:
- Crawl the specified BASE_URL and its subpages
- Generate text embeddings for the content
- Index the content and embeddings in OpenSearch

2. The indexed content can then be searched using hybrid search, combining traditional keyword search with semantic similarity.

## OpenSearch Index Configuration

The project creates an OpenSearch index with the following features:
- Text field with standard analyzer for keyword search
- k-NN vector field for semantic search using HNSW algorithm
- Additional metadata fields for URLs, titles, and crawl information

## Architecture

The project consists of several key components:

1. **DocumentCrawler**: Handles web crawling and content extraction
2. **TextEmbedder**: Generates vector embeddings for text content
3. **OpenSearchClient**: Manages interaction with AWS OpenSearch
4. **Main Script**: Orchestrates the entire pipeline

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## License

This project is licensed under the MIT License - see the LICENSE file for details.

