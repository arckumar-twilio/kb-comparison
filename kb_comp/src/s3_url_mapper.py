"""Parallel S3 URL mapping script.

This script processes JSON files from S3 in parallel to create a mapping 
between filenames and their source URLs.
"""

import json
import boto3
import os
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Tuple, Optional
import logging
from pathlib import Path
import dotenv

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def load_aws_credentials(env_file: str = 'aws.env') -> None:
    """Load AWS credentials from environment file.
    
    Args:
        env_file: Path to the environment file containing AWS credentials
    """
    if os.path.exists(env_file):
        dotenv.load_dotenv(env_file)
        logger.info(f"Loaded AWS credentials from {env_file}")
    else:
        logger.warning(f"Environment file {env_file} not found, using default AWS credentials")


def process_s3_object(s3_client: boto3.client, bucket_name: str, obj_key: str) -> Optional[Tuple[str, str]]:
    """Process a single S3 object and extract URL mapping.
    
    Args:
        s3_client: Boto3 S3 client
        bucket_name: S3 bucket name
        obj_key: S3 object key
        
    Returns:
        Tuple of (filename, url) or None if processing failed
    """
    try:
        # Get the file from S3
        response = s3_client.get_object(Bucket=bucket_name, Key=obj_key)
        data = json.loads(response['Body'].read())
        
        # Extract filename and URL
        filename = obj_key.split('/')[-1]
        url = data.get('url', '')
        
        if not url:
            logger.warning(f"No URL found in {filename}")
            return None
            
        logger.debug(f"Processed {filename}: {url}")
        return (filename, url)
        
    except Exception as e:
        logger.error(f"Error processing {obj_key}: {str(e)}")
        return None


def get_s3_objects(s3_client: boto3.client, bucket_name: str, prefix: str, max_keys: Optional[int] = None) -> List[str]:
    """Get list of S3 object keys matching the prefix.
    
    Args:
        s3_client: Boto3 S3 client
        bucket_name: S3 bucket name
        prefix: S3 prefix to filter objects
        max_keys: Maximum number of keys to return (None for all)
        
    Returns:
        List of S3 object keys
    """
    object_keys = []
    paginator = s3_client.get_paginator('list_objects_v2')
    
    page_iterator = paginator.paginate(Bucket=bucket_name, Prefix=prefix)
    if max_keys:
        page_iterator = paginator.paginate(Bucket=bucket_name, Prefix=prefix, MaxKeys=max_keys)
    
    for page in page_iterator:
        for obj in page.get('Contents', []):
            if obj['Key'].endswith('.json'):
                object_keys.append(obj['Key'])
                
        # If max_keys is set, only process first page
        if max_keys:
            break
            
    return object_keys


def create_url_mapping_parallel(
    bucket_name: str,
    prefix: str,
    output_file: str = 'url_mapping.json',
    max_workers: int = 10,
    max_keys: Optional[int] = None,
    env_file: str = 'aws.env'
) -> Dict[str, str]:
    """Create URL mapping from S3 JSON files in parallel.
    
    Args:
        bucket_name: S3 bucket name
        prefix: S3 prefix to filter objects
        output_file: Output JSON file path
        max_workers: Maximum number of parallel workers
        max_keys: Maximum number of files to process (None for all)
        env_file: Environment file with AWS credentials
        
    Returns:
        Dictionary mapping filenames to URLs
    """
    # Load AWS credentials
    load_aws_credentials(env_file)
    
    # Initialize S3 client
    s3_client = boto3.client('s3')
    
    # Get list of objects to process
    logger.info(f"Fetching object list from s3://{bucket_name}/{prefix}")
    object_keys = get_s3_objects(s3_client, bucket_name, prefix, max_keys)
    logger.info(f"Found {len(object_keys)} JSON files to process")
    
    if not object_keys:
        logger.warning("No JSON files found to process")
        return {}
    
    # Process files in parallel
    url_mapping = {}
    processed_count = 0
    failed_count = 0
    
    logger.info(f"Processing files with {max_workers} parallel workers...")
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_key = {
            executor.submit(process_s3_object, s3_client, bucket_name, key): key 
            for key in object_keys
        }
        
        # Collect results as they complete
        for future in as_completed(future_to_key):
            key = future_to_key[future]
            try:
                result = future.result()
                if result:
                    filename, url = result
                    url_mapping[filename] = url
                    processed_count += 1
                else:
                    failed_count += 1
                    
                # Log progress every 100 files
                if (processed_count + failed_count) % 100 == 0:
                    logger.info(f"Progress: {processed_count + failed_count}/{len(object_keys)} files processed")
                    
            except Exception as e:
                logger.error(f"Unexpected error processing {key}: {str(e)}")
                failed_count += 1
    
    # Save mapping to file
    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_file, 'w') as f:
        json.dump(url_mapping, f, indent=2)
    
    logger.info(f"URL mapping completed:")
    logger.info(f"  - Successfully processed: {processed_count} files")
    logger.info(f"  - Failed: {failed_count} files")
    logger.info(f"  - Output saved to: {output_file}")
    
    return url_mapping


def main():
    """Main function to run the URL mapping script."""
    parser = argparse.ArgumentParser(description='Create URL mapping from S3 JSON files in parallel')
    parser.add_argument('--bucket', required=True, help='S3 bucket name')
    parser.add_argument('--prefix', required=True, help='S3 prefix to filter objects')
    parser.add_argument('--output', default='url_mapping.json', help='Output JSON file path')
    parser.add_argument('--max-workers', type=int, default=10, help='Maximum number of parallel workers')
    parser.add_argument('--max-keys', type=int, help='Maximum number of files to process')
    parser.add_argument('--env-file', default='aws.env', help='Environment file with AWS credentials')
    parser.add_argument('--verbose', '-v', action='store_true', help='Enable verbose logging')
    
    args = parser.parse_args()
    
    # Set logging level
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # Run the mapping
    url_mapping = create_url_mapping_parallel(
        bucket_name=args.bucket,
        prefix=args.prefix,
        output_file=args.output,
        max_workers=args.max_workers,
        max_keys=args.max_keys,
        env_file=args.env_file
    )
    
    print(f"Created mapping for {len(url_mapping)} files")


if __name__ == "__main__":
    main() 