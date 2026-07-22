# TODO List: AWS OpenSearch Hybrid Search for LLM Serving (with Crawling)

## Phase 1: Understanding the Core Concepts & Planning
- [x] **Research & Understand:**
    - [x] Deep dive into Sparse Search (TF-IDF, BM25).
    - [x] Deep dive into Dense Search (Vector Search, Semantic Search).
    - [x] Understand how Hybrid Search combines sparse and dense approaches.
    - [x] Review AWS OpenSearch k-NN capabilities and limitations.
    - [x] Sketch out the end-to-end data flow (Crawling -> Ingestion -> Query -> LLM Augmentation).
- [x] **Tooling & Library Decisions:**
    - [x] **Select and configure `crawl4ai` for fetching and extracting content from all pages under a specific base URL.**
    - [x] (Optional, if needed beyond `crawl4ai` capabilities) Choose a Python library for HTML parsing (e.g., `BeautifulSoup`) for any post-processing of `crawl4ai` output.
    - [x] Select a sentence transformer model for generating embeddings (e.g., from Hugging Face, Amazon Titan, Cohere). Note its output dimension.
    - [x] Select an OpenSearch client library for Python (e.g., `opensearch-py`).

## Phase 2: Data Preparation and Ingestion
- [x] **Content Crawling & Extraction (using `crawl4ai`):**
    - [x] **Define the scope of the crawl (specific base URL, depth, inclusion/exclusion patterns).**
    - [x] **Implement script/logic to configure and run `crawl4ai` to fetch and extract main textual content from all relevant pages under the base URL.**
        - [x] Ensure `crawl4ai` is set up to effectively remove HTML tags and filter irrelevant sections (navbars, footers, ads).
        - [x] Verify the quality and cleanliness of the text extracted by `crawl4ai`.
        - [x] Handle potential output formats from `crawl4ai` (e.g., individual files, structured data).
- [x] **Content Chunking:**
    - [x] Define a chunking strategy for the crawled content (e.g., by paragraph, fixed size with overlap).
    - [x] Implement script/function to split the extracted text (from `crawl4ai`) into smaller chunks.
- [x] **Embedding Generation:**
    - [x] Set up the chosen sentence transformer model.
    - [x] Implement script/function to generate vector embeddings for each text chunk.
- [x] **Data Structuring for OpenSearch:**
    - [x] Define the JSON structure for each document to be indexed (text chunk, embedding, metadata like source URL, chunk ID, original page title if available).
    - [x] Implement script/function to transform chunks and embeddings into this JSON format.

## Phase 3: Setting up AWS OpenSearch Service
- [x] **Create OpenSearch Service Domain:**
    - [x] Log in to AWS Management Console.
    - [x] Navigate to OpenSearch Service.
    - [x] Initiate "Create domain" process.
    - [x] Configure Domain Name.
    - [x] Select Deployment Type (e.g., "Development and testing").
    - [x] Choose OpenSearch Version.
    - [x] Select a k-NN compatible Instance Type.
    - [x] Set Number of Nodes.
    - [x] Configure EBS Storage.
    - [x] Configure Network Access (VPC preferred, or Public with strict IP policy).
    - [x] Enable Fine-Grained Access Control (FGAC).
        - [x] Create and securely store Master User credentials.
    - [x] Ensure Encryption at Rest and In-Transit are enabled.
    - [x] Review and launch the domain (wait for provisioning).
- [x] **Security Configuration:**
    - [x] Define IAM policies for the role/user that will interact with OpenSearch (data ingestion script, application).
    - [x] Access OpenSearch Dashboards using the Master User credentials.
    - [x] Configure FGAC:
        - [x] Create OpenSearch roles (e.g., `indexing_role`, `querying_role`).
        - [x] Map IAM users/roles to these OpenSearch roles.
- [x] **Define OpenSearch Index Mapping:**
    - [x] Design the index mapping schema:
        - [x] Define a `text` field for original content (for sparse search).
        - [x] Define a `knn_vector` field for embeddings:
            - [x] Specify `dimension` (matching embedding model).
            - [x] Choose `method` (e.g., `hnsw`).
            - [x] Choose `engine` (e.g., `lucene`, `nmslib`, `faiss`).
            - [x] Specify method parameters if needed (e.g., `m`, `ef_construction` for `hnsw`).
        - [x] Define fields for any other metadata (e.g., `source_url` as `keyword`).
    - [x] Write the JSON for the index mapping.
    - [x] Use OpenSearch REST API (e.g., `curl`, Postman, or `opensearch-py` client) to create the index with the defined mapping.

## Phase 4: Indexing the Data
- [x] **Connect to OpenSearch:**
    - [x] In your ingestion script, implement connection logic to the OpenSearch domain endpoint using `opensearch-py`.
    - [x] Configure authentication (IAM-based or username/password for FGAC internal users).
- [x] **Ingest Documents:**
    - [x] Loop through the prepared JSON documents (text chunks + embeddings from crawled content).
    - [x] Use the `opensearch-py` client to index documents into the created OpenSearch index.
    - [x] Consider using the OpenSearch Bulk API for efficiency if ingesting many documents.

## Phase 5: Implementing Hybrid Search
- [x] **User Query Preparation:**
    - [x] Implement logic to take a raw user query string.
    - [x] Generate an embedding for the query string using the *same* sentence transformer model.
- [x] **Formulate Hybrid Search Query:**
    - [x] Design the OpenSearch query structure (e.g., using a `bool` query).
    - [x] Include a `knn` query clause for dense search (using the query vector).
    - [x] Include a `match` (or `multi_match`) query clause for sparse search (using the raw query string).
- [x] **Execute Query & Retrieve Results:**
    - [x] Implement logic to send the hybrid search query to OpenSearch.
    - [x] Retrieve the search results.
- [x] **Result Combination and Re-ranking:**
    - [x] Choose a re-ranking strategy (e.g., score normalization + weighted combination, Reciprocal Rank Fusion - RRF).
    - [x] Implement the chosen re-ranking logic to produce a single, ranked list of documents.
    - [x] Experiment with weights/parameters for the re-ranking strategy.

## Phase 6: Integrating with the LLM
- [ ] **Construct LLM Prompt:**
    - [ ] Select the top N re-ranked documents from OpenSearch results.
    - [ ] Concatenate the text content of these documents to form the context.
    - [ ] Create a prompt template that includes:
        - [ ] Original user query.
        - [ ] Retrieved context.
        - [ ] Instructions for the LLM.
- [ ] **LLM Interaction:**
    - [ ] Implement logic to send the augmented prompt to your LLM.
    - [ ] Receive and process the LLM's response.

## Phase 7: Testing, Iteration, and Deployment
- [x] **Initial Testing:**
    - [x] Test with a sample base URL and a few sample queries.
    - [x] Verify that data is crawled and ingested correctly.
    - [x] Check if search results are relevant.
- [x] **Evaluation & Tuning:**
    - [x] Define metrics for search relevance (if possible).
    - [x] Tune `crawl4ai` configuration for optimal content extraction.
    - [x] Tune chunking strategy.
    - [x] Tune embedding model (if necessary).
    - [x] Tune hybrid search query parameters (e.g., k for k-NN, m for text search).
    - [x] Tune re-ranking logic and weights.
- [x] **Logging & Monitoring:**
    - [x] Implement logging for the crawling and ingestion pipeline.
    - [x] Implement logging for search queries and LLM interactions.
    - [x] Set up AWS CloudWatch alarms/dashboards for OpenSearch domain health and performance.
- [x] **Error Handling:**
    - [x] Implement robust error handling throughout all scripts and processes, including the crawling phase.
- [x] **Cost Management:**
    - [x] Monitor AWS costs associated with OpenSearch.
    - [x] Shut down development resources when not in use.
- [x] **Documentation:**
    - [x] Document the setup process, including `crawl4ai` configuration.
    - [x] Document the code and any important decisions made.
- [ ] **Deployment (Future):**
    - [ ] Plan for deploying the ingestion pipeline (e.g., as a Lambda function, scheduled job for periodic recrawls).
    - [ ] Plan for deploying the query service (e.g., as an API endpoint).

This list should help you track your progress. Good luck!
