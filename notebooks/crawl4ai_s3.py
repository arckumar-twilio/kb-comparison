import asyncio
import json
import boto3
from datetime import datetime
import hashlib
from urllib.parse import urlparse
import time
from typing import List, Dict, Optional
from dataclasses import dataclass
import logging
from pathlib import Path

# Crawl4AI imports
from crawl4ai import (
    AsyncWebCrawler, 
    CrawlerRunConfig, 
    CacheMode,
    LXMLWebScrapingStrategy,
    BrowserConfig,
    CrawlResult,
    DisplayMode,
    CrawlerMonitor
)
from crawl4ai.async_dispatcher import (
    MemoryAdaptiveDispatcher,
    SemaphoreDispatcher,
    RateLimiter
)

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
from crawl4ai.content_filter_strategy import PruningContentFilter

@dataclass
class ProcessedResult:
    url: str
    success: bool
    data: Optional[Dict] = None
    error: Optional[str] = None
    duration: float = 0.0
    memory_usage: float = 0.0

class Crawl4AiDocumentationScraper:
    def __init__(self, s3_bucket_name: Optional[str] = None, max_concurrent: int = 10, local_output_dir: str = "scraped_data"):
        self.s3_client = boto3.client('s3') if s3_bucket_name else None
        self.bucket_name = s3_bucket_name
        self.max_concurrent = max_concurrent
        self.local_output_dir = Path(local_output_dir)
        
        # Create local output directory if using local storage
        if not s3_bucket_name:
            self.local_output_dir.mkdir(parents=True, exist_ok=True)
            (self.local_output_dir / "processed-content-v2").mkdir(parents=True, exist_ok=True)
        
        # Configure logging
        logging.basicConfig(level=logging.INFO)
        self.logger = logging.getLogger(__name__)
        
        # Configure browser settings
        self.browser_config = BrowserConfig(
            headless=True,
            verbose=False,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        )
        
        # Configure crawler settings
        self.crawler_config = CrawlerRunConfig(
            # Use LXML for better performance (up to 20x faster than BeautifulSoup)
            scraping_strategy=LXMLWebScrapingStrategy(),
            cache_mode=CacheMode.BYPASS,  # Always get fresh content
            
            # Page settings
            word_count_threshold=10,
            wait_until="domcontentloaded",
            page_timeout=30000,  # 30 seconds
            delay_before_return_html=0.1,
            
            # Content extraction settings
            target_elements=['main', 'article'],
            only_text=False,  # We want full content
            remove_forms=True,
            excluded_tags=[
                            'nav', 'header', 'footer', 'aside',  # Navigation
                            'form', 'button', 'input',           # Forms/buttons
                            'script', 'style', 'noscript',       # Scripts
                            'iframe', 'embed'                    # Embedded content
                        ],
            
            # Performance settings
            stream=False,  # We'll handle batching manually
            verbose=False,
            
            # Media handling (disable for better performance)
            screenshot=False,
            exclude_external_images=True,
            exclude_social_media_links=True,
            remove_overlay_elements=True,
            markdown_generator=DefaultMarkdownGenerator(
                content_filter=PruningContentFilter(threshold=0.48),
                options={
                    "body_width": 0,      # No line wrapping
                    "citations": True,    # Number references
                    "ignore_links": False # Keep internal navigation
                }
            )
        )
    
    def _extract_structured_content(self, result: CrawlResult) -> Dict:
        """Convert Crawl4AI result to our structured format"""
        
        # Generate unique ID
        url_hash = hashlib.md5(result.url.encode()).hexdigest()[:12]
        
        # Extract main content
        main_content = result.markdown.raw_markdown if result.markdown else ""
        
        # Clean and structure the content
        word_count = len(main_content.split()) if main_content else 0
        
        # Extract code blocks from markdown
        code_blocks = self._extract_code_blocks_from_markdown(main_content)
        
        # Process links from Crawl4AI result
        internal_links = []
        external_links = []
        
        if result.links:
            internal = result.links.get('internal', [])
            external = result.links.get('external', [])
            
            for link in internal[:20]:  # Limit for performance
                if hasattr(link, 'href') and hasattr(link, 'text'):
                    internal_links.append({
                        'text': link.text or '',
                        'url': link.href or ''
                    })
            
            for link in external[:10]:  # Fewer external links
                if hasattr(link, 'href') and hasattr(link, 'text'):
                    external_links.append({
                        'text': link.text or '',
                        'url': link.href or ''
                    })
        
        # Extract headings (Crawl4AI provides structured content)
        headings = self._extract_headings_from_markdown(main_content)
        
        # Extract title
        title = result.metadata.get('title', '') if result.metadata else ''
        if not title and headings:
            title = headings[0]['text']  # Use first heading as title
        
        return {
            'id': url_hash,
            'url': result.url,
            'title': title or 'Untitled',
            'content': main_content,
            'scraped_at': datetime.utcnow().isoformat() + 'Z',
            'domain': urlparse(result.url).netloc,
            'word_count': word_count,
            'metadata': {
                'code_blocks': code_blocks,
                'links': internal_links + external_links,
                'headings': headings,
                'content_type': 'documentation',
                'language': 'en',
                'success_score': result.success,
                'crawl4ai_metadata': result.metadata or {}
            }
        }
    
    def _extract_code_blocks_from_markdown(self, markdown_content: str) -> List[Dict]:
        """Extract code blocks from markdown content"""
        import re
        
        code_blocks = []
        # Pattern for fenced code blocks
        pattern = r'```(\w+)?\n(.*?)\n```'
        matches = re.findall(pattern, markdown_content, re.DOTALL)
        
        for language, code in matches:
            if len(code.strip()) > 10:  # Only meaningful code blocks
                code_blocks.append({
                    'language': language or 'unknown',
                    'code': code.strip()
                })
        
        return code_blocks
    
    def _extract_headings_from_markdown(self, markdown_content: str) -> List[Dict]:
        """Extract headings from markdown content"""
        import re
        
        headings = []
        lines = markdown_content.split('\n')
        
        for line in lines:
            line = line.strip()
            if line.startswith('#'):
                level = len(line) - len(line.lstrip('#'))
                text = line.lstrip('#').strip()
                if text and level <= 6:
                    headings.append({
                        'level': level,
                        'text': text
                    })
        
        return headings[:20]  # Limit to first 20 headings
    
    def _sanitize_url_for_filename(self, url: str) -> str:
        """Convert URL to a filesystem-safe filename"""
        import re
        
        # Remove protocol
        filename = url.replace('https://', '').replace('http://', '')
        
        # Replace filesystem-unsafe characters with safe alternatives
        filename = re.sub(r'[<>:"/\\|?*]', '_', filename)
        # filename = filename.replace('.', '_dot_')
        filename = filename.replace('#', '_hash_')
        filename = filename.replace('%', '_percent_')
        filename = filename.replace('&', '_and_')
        filename = filename.replace('=', '_eq_')
        filename = filename.replace('+', '_plus_')
        
        # Limit length to avoid filesystem issues (most filesystems support 255 chars)
        if len(filename) > 200:
            filename = filename[:200]
        
        return filename

    async def save_locally_async(self, processed_results: List[ProcessedResult]) -> Dict:
        """Save results to local filesystem asynchronously"""
        
        def save_single_result_local(result: ProcessedResult) -> str:
            """Save a single result to local filesystem"""
            if not result.success or not result.data:
                return None
                
            try:
                content_data = result.data
                domain = content_data['domain']
                
                # Use sanitized URL as filename
                filename = self._sanitize_url_for_filename(content_data['url'])
                
                # Create domain directory
                domain_dir = self.local_output_dir / "processed-content-v2" / domain
                domain_dir.mkdir(parents=True, exist_ok=True)
                
                # Save as markdown file with just the content
                md_file = domain_dir / f"{filename}.md"
                md_content = f"url: {content_data['url']} \n\n" + content_data['content']  # Just the raw content
                
                # Debug logging
                self.logger.info(f"Attempting to save locally: {md_file}")
                self.logger.info(f"Content size: {len(md_content)} bytes")
                
                try:
                    with open(md_file, 'w', encoding='utf-8') as f:
                        f.write(md_content)
                    
                    self.logger.info(f"Successfully saved: {md_file}")
                    return str(md_file)
                    
                except Exception as file_error:
                    self.logger.error(f"Local file save error for {md_file}: {str(file_error)}")
                    raise
                
            except Exception as e:
                self.logger.error(f"Failed to save {result.url} locally: {str(e)}")
                return None
        
        # Run local saves in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        
        successful_saves = []
        failed_saves = []
        
        # Process saves concurrently
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(10, len(processed_results))) as executor:
            save_tasks = [
                loop.run_in_executor(executor, save_single_result_local, result)
                for result in processed_results if result.success
            ]
            
            save_results = await asyncio.gather(*save_tasks, return_exceptions=True)
            
            for i, save_result in enumerate(save_results):
                if isinstance(save_result, Exception):
                    failed_saves.append(processed_results[i].url)
                    self.logger.error(f"Failed save for {processed_results[i].url}: {str(save_result)}")
                elif save_result:
                    successful_saves.append(save_result)
                else:
                    failed_saves.append(processed_results[i].url)
        
        return {
            'successful_saves': len(successful_saves),
            'failed_saves': len(failed_saves),
            'saved_files': successful_saves
        }
    
    async def save_to_s3_async(self, processed_results: List[ProcessedResult]) -> Dict:
        """Save results to S3 asynchronously"""
        
        def save_single_result(result: ProcessedResult) -> str:
            """Save a single result to S3"""
            if not result.success or not result.data:
                return None
                
            try:
                content_data = result.data
                domain = content_data['domain']
                
                # Use sanitized URL as filename
                filename = self._sanitize_url_for_filename(content_data['url'])
                
                # Save as markdown file with just the content
                md_key = f"processed-content-v2/{domain}/{filename}.md"
                md_content = content_data['content']  # Just the raw content
                
                # Debug logging
                self.logger.info(f"Attempting to save to S3: {md_key}")
                self.logger.info(f"Content size: {len(md_content)} bytes")
                
                try:
                    response = self.s3_client.put_object(
                        Bucket=self.bucket_name,
                        Key=md_key,
                        Body=md_content.encode('utf-8'),
                        ContentType='text/markdown',
                        Metadata={
                            'source-url': content_data['url'],
                            'scraped-at': content_data['scraped_at'],
                            'content-type': 'markdown-documentation',
                            'crawl4ai-powered': 'true'
                        }
                    )
                    
                    # Log response details
                    self.logger.info(f"S3 upload response: {response}")
                    return md_key
                    
                except Exception as s3_error:
                    # Get detailed error information
                    error_info = str(s3_error)
                    if hasattr(s3_error, 'response'):
                        error_info = f"{error_info} - Response: {s3_error.response}"
                    
                    self.logger.error(f"S3 upload error for {md_key}: {error_info}")
                    self.logger.error(f"Current AWS credentials: {boto3.client('sts').get_caller_identity()}")
                    raise
                
            except Exception as e:
                self.logger.error(f"Failed to save {result.url} to S3: {str(e)}")
                return None
        
        # Run S3 uploads in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        
        successful_saves = []
        failed_saves = []
        
        # Process saves concurrently
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(10, len(processed_results))) as executor:
            save_tasks = [
                loop.run_in_executor(executor, save_single_result, result)
                for result in processed_results if result.success
            ]
            
            save_results = await asyncio.gather(*save_tasks, return_exceptions=True)
            
            for i, save_result in enumerate(save_results):
                if isinstance(save_result, Exception):
                    failed_saves.append(processed_results[i].url)
                    self.logger.error(f"Failed save for {processed_results[i].url}: {str(save_result)}")
                elif save_result:
                    successful_saves.append(save_result)
                else:
                    failed_saves.append(processed_results[i].url)
        
        return {
            'successful_saves': len(successful_saves),
            'failed_saves': len(failed_saves),
            'saved_keys': successful_saves
        }
    
    async def save_results_async(self, processed_results: List[ProcessedResult]) -> Dict:
        """Save results either to S3 or locally based on configuration"""
        if self.bucket_name:
            # Save to S3
            self.logger.info("Saving results to S3...")
            return await self.save_to_s3_async(processed_results)
        else:
            # Save locally
            self.logger.info("Saving results locally...")
            return await self.save_locally_async(processed_results)
    
    async def scrape_urls_parallel(self, urls: List[str], 
                                 use_memory_adaptive: bool = True,
                                 progress_callback=None) -> Dict:
        """Scrape multiple URLs in parallel using Crawl4AI"""
        
        self.logger.info(f"Starting Crawl4AI scraping of {len(urls)} URLs")
        start_time = time.time()
        
        # Choose dispatcher strategy
        if use_memory_adaptive:
            dispatcher = MemoryAdaptiveDispatcher(
                memory_threshold_percent=85.0,  # Pause if memory exceeds 85%
                check_interval=1.0,
                max_session_permit=self.max_concurrent,
                rate_limiter=RateLimiter(
                    base_delay=(0.5, 1.0),  # Random delay between 0.5-1.0 seconds
                    max_delay=10.0,
                    max_retries=2
                ),
                monitor=CrawlerMonitor()
            )
        else:
            dispatcher = SemaphoreDispatcher(
                semaphore_count=self.max_concurrent,
                rate_limiter=RateLimiter(
                    base_delay=(0.5, 1.0),
                    max_delay=10.0,
                    max_retries=2
                ),
                monitor=CrawlerMonitor()
            )
        
        processed_results = []
        
        async with AsyncWebCrawler(config=self.browser_config) as crawler:
            try:
                # Crawl all URLs
                crawl_results = await crawler.arun_many(
                    urls=urls,
                    config=self.crawler_config,
                    dispatcher=dispatcher
                )
                
                # Process results
                for i, result in enumerate(crawl_results, 1):
                    start_process = time.time()
                    
                    if result.success:
                        try:
                            structured_data = self._extract_structured_content(result)
                            
                            processed_result = ProcessedResult(
                                url=result.url,
                                success=True,
                                data=structured_data,
                                duration=getattr(result.dispatch_result, 'end_time', 0) - 
                                        getattr(result.dispatch_result, 'start_time', 0) 
                                        if hasattr(result, 'dispatch_result') else 0,
                                memory_usage=getattr(result.dispatch_result, 'memory_usage', 0)
                                           if hasattr(result, 'dispatch_result') else 0
                            )
                            
                            self.logger.info(f"✓ [{i}/{len(urls)}] {result.url} "
                                           f"({len(structured_data['content'])} chars)")
                            
                        except Exception as e:
                            processed_result = ProcessedResult(
                                url=result.url,
                                success=False,
                                error=f"Processing error: {str(e)}"
                            )
                            self.logger.error(f"✗ [{i}/{len(urls)}] {result.url} - Processing failed: {str(e)}")
                    else:
                        processed_result = ProcessedResult(
                            url=result.url,
                            success=False,
                            error=result.error_message or "Unknown crawling error"
                        )
                        self.logger.error(f"✗ [{i}/{len(urls)}] {result.url} - {result.error_message}")
                    
                    processed_results.append(processed_result)
                    
                    # Call progress callback if provided
                    if progress_callback:
                        await progress_callback(i, len(urls), processed_result)
                
            except Exception as e:
                self.logger.error(f"Critical error during crawling: {str(e)}")
                raise
        
        total_time = time.time() - start_time
        
        # Save successful results
        successful_results = [r for r in processed_results if r.success]
        save_summary = await self.save_results_async(successful_results)
        
        # Calculate statistics
        total_content_size = sum(len(r.data['content']) for r in successful_results if r.data)
        total_memory_usage = sum(r.memory_usage for r in processed_results if r.memory_usage > 0)
        avg_memory = total_memory_usage / len(processed_results) if processed_results else 0
        
        # Generate summary
        summary = {
            'total_urls': len(urls),
            'successful_scrapes': len(successful_results),
            'failed_scrapes': len(urls) - len(successful_results),
            'total_time': total_time,
            'average_time_per_url': total_time / len(urls),
            'urls_per_second': len(urls) / total_time,
            'total_content_size': total_content_size,
            'average_content_size': total_content_size / len(successful_results) if successful_results else 0,
            'average_memory_usage': avg_memory,
            'storage_summary': save_summary,
            'storage_type': 'S3' if self.bucket_name else 'local',
            'failed_urls': [r.url for r in processed_results if not r.success],
            'crawler_type': 'crawl4ai'
        }
        
        storage_info = f"S3 bucket: {self.bucket_name}" if self.bucket_name else f"Local directory: {self.local_output_dir}"
        
        self.logger.info(f"""
        Crawl4AI Scraping Summary:
        - Total URLs: {summary['total_urls']}
        - Successful: {summary['successful_scrapes']}
        - Failed: {summary['failed_scrapes']}
        - Total Time: {summary['total_time']:.2f}s
        - Average per URL: {summary['average_time_per_url']:.2f}s
        - URLs/second: {summary['urls_per_second']:.2f}
        - Total Content: {summary['total_content_size']:,} chars
        - Average Memory: {summary['average_memory_usage']:.1f} MB
        - Storage: {summary['storage_summary']['successful_saves']} saves to {summary['storage_type']}
        - {storage_info}
        """)
        
        return summary
    
    async def scrape_urls_streaming(self, urls: List[str], 
                                  batch_size: int = 50,
                                  progress_callback=None) -> Dict:
        """Scrape URLs using streaming mode for real-time processing"""
        
        self.logger.info(f"Starting streaming scrape of {len(urls)} URLs in batches of {batch_size}")
        start_time = time.time()
        
        # Configure for streaming
        streaming_config = self.crawler_config.clone(stream=True)
        
        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=80.0,
            check_interval=0.5,
            max_session_permit=min(self.max_concurrent, batch_size),
            rate_limiter=RateLimiter(
                base_delay=(0.3, 0.8),
                max_delay=5.0,
                max_retries=1
            )
        )
        
        processed_results = []
        processed_count = 0
        
        # Process in batches
        for batch_start in range(0, len(urls), batch_size):
            batch_urls = urls[batch_start:batch_start + batch_size]
            batch_num = batch_start // batch_size + 1
            total_batches = (len(urls) + batch_size - 1) // batch_size
            
            self.logger.info(f"Processing batch {batch_num}/{total_batches} ({len(batch_urls)} URLs)")
            
            async with AsyncWebCrawler(config=self.browser_config) as crawler:
                # Get async iterator for streaming
                result_stream = await crawler.arun_many(
                    urls=batch_urls,
                    config=streaming_config,
                    dispatcher=dispatcher
                )
                
                # Process results as they arrive
                async for result in result_stream:
                    processed_count += 1
                    
                    if result.success:
                        try:
                            structured_data = self._extract_structured_content(result)
                            processed_result = ProcessedResult(
                                url=result.url,
                                success=True,
                                data=structured_data
                            )
                            
                            # Save immediately for streaming mode
                            await self.save_results_async([processed_result])
                            
                            storage_type = "S3" if self.bucket_name else "locally"
                            self.logger.info(f"✓ [{processed_count}/{len(urls)}] {result.url} - Saved {storage_type}")
                            
                        except Exception as e:
                            processed_result = ProcessedResult(
                                url=result.url,
                                success=False,
                                error=f"Processing error: {str(e)}"
                            )
                            self.logger.error(f"✗ [{processed_count}/{len(urls)}] {result.url} - {str(e)}")
                    else:
                        processed_result = ProcessedResult(
                            url=result.url,
                            success=False,
                            error=result.error_message or "Crawling failed"
                        )
                        self.logger.error(f"✗ [{processed_count}/{len(urls)}] {result.url} - {result.error_message}")
                    
                    processed_results.append(processed_result)
                    
                    if progress_callback:
                        await progress_callback(processed_count, len(urls), processed_result)
            
            # Brief pause between batches
            if batch_start + batch_size < len(urls):
                await asyncio.sleep(1)
        
        total_time = time.time() - start_time
        successful_results = [r for r in processed_results if r.success]
        
        summary = {
            'total_urls': len(urls),
            'successful_scrapes': len(successful_results),
            'failed_scrapes': len(urls) - len(successful_results),
            'total_time': total_time,
            'average_time_per_url': total_time / len(urls),
            'urls_per_second': len(urls) / total_time,
            'processing_mode': 'streaming',
            'batch_size': batch_size,
            'failed_urls': [r.url for r in processed_results if not r.success],
            'crawler_type': 'crawl4ai_streaming'
        }
        
        return summary

# Utility functions
async def load_urls_from_file_async(file_path: str) -> List[str]:
    """Load URLs from a text file asynchronously"""
    urls = []
    try:
        with open(file_path, 'r') as f:
            for line in f:
                url = line.strip()
                if url and not url.startswith('#'):
                    urls.append(url)
        return urls
    except FileNotFoundError:
        print(f"Error: File {file_path} not found")
        return []

# Example usage functions
async def main_basic(s3_bucket, urls):
    
    scraper = Crawl4AiDocumentationScraper(
        s3_bucket_name=s3_bucket,
        max_concurrent=5,
        local_output_dir="scraped_data"  # Used when s3_bucket is None
    )
    
    # Progress callback
    async def progress_callback(current, total, result):
        if result.success:
            print(f"Progress: {current}/{total} - ✓ {result.url}")
        else:
            print(f"Progress: {current}/{total} - ✗ {result.url} - {result.error}")
    
    summary = await scraper.scrape_urls_parallel(
        urls, 
        use_memory_adaptive=True,
        progress_callback=progress_callback
    )
    
    storage_type = "S3" if s3_bucket else "local filesystem"
    print("\n" + "="*60)
    print(f"CRAWL4AI SCRAPING COMPLETED - Saved to {storage_type}")
    print("="*60)
    print(f"Success rate: {summary['successful_scrapes']}/{summary['total_urls']} "
          f"({summary['successful_scrapes']/summary['total_urls']*100:.1f}%)")
    print(f"Performance: {summary['urls_per_second']:.2f} URLs/second")
    print(f"Average content size: {summary['average_content_size']:,.0f} characters")
    print(f"Storage type: {summary['storage_type']}")
    
    if not s3_bucket:
        print(f"Files saved to: {scraper.local_output_dir}/processed-content-v2/")

async def main_large_scale(s3_bucket_name, local_output_dir="scraped_data"):
    """Example for large scale scraping with batching"""
    
    # Load URLs from file
    urls = await load_urls_from_file_async('urls.txt')
    
    if not urls:
        print("No URLs found. Create a 'urls.txt' file with one URL per line.")
        return
    
    scraper = Crawl4AiDocumentationScraper(
        s3_bucket_name=s3_bucket_name,
        max_concurrent=15,  # Conservative for large batches
        local_output_dir=local_output_dir
    )
    
    # For very large lists, use streaming mode
    if len(urls) > 1000:
        print(f"Large URL list detected ({len(urls)} URLs). Using streaming mode.")
        
        summary = await scraper.scrape_urls_streaming(
            urls,
            batch_size=100,
            progress_callback=None  # Can add if needed
        )
    else:
        # Regular parallel processing
        summary = await scraper.scrape_urls_parallel(
            urls,
            use_memory_adaptive=True
        )
    
    # Save final summary
    with open('crawl4ai_scraping_summary.json', 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\n{'='*60}")
    print("FINAL CRAWL4AI SUMMARY")
    print(f"{'='*60}")
    print(f"Total URLs processed: {len(urls)}")
    print(f"Total successful: {summary['successful_scrapes']}")
    print(f"Total failed: {summary['failed_scrapes']}")
    print(f"Overall success rate: {summary['successful_scrapes']/len(urls)*100:.1f}%")
    print(f"Total time: {summary['total_time']:.2f}s")
    print(f"Performance: {summary['urls_per_second']:.2f} URLs/second")
    
    if summary.get('failed_urls'):
        print(f"\nFailed URLs saved to crawl4ai_scraping_summary.json")

async def compare_scrapers():
    """Compare Crawl4AI vs traditional scraping on same URLs"""
    test_urls = [
        "https://docs.python.org/3/tutorial/",
        "https://fastapi.tiangolo.com/tutorial/",
        "https://docs.docker.com/get-started/"
    ]
    
    print("Comparing scraping methods...")
    
    # Test Crawl4AI
    crawl4ai_scraper = Crawl4AiDocumentationScraper(
        s3_bucket_name=None,  # Test local saving
        max_concurrent=3
    )
    
    start_time = time.time()
    crawl4ai_summary = await crawl4ai_scraper.scrape_urls_parallel(test_urls, use_memory_adaptive=False)
    crawl4ai_time = time.time() - start_time
    
    print(f"\nCrawl4AI Results:")
    print(f"- Time: {crawl4ai_time:.2f}s")
    print(f"- Success: {crawl4ai_summary['successful_scrapes']}/{crawl4ai_summary['total_urls']}")
    print(f"- Speed: {crawl4ai_summary['urls_per_second']:.2f} URLs/sec")
    print(f"- Avg content size: {crawl4ai_summary.get('average_content_size', 0):,.0f} chars")

if __name__ == "__main__":
    # Basic example
    urls = [
        "https://www.twilio.com/docs/flex/onboarding-guide/configure-skill-based-routing",
        
    ]
    # s3_bucket = 'zbadash-kb-crawl4ai'
    s3_bucket = None
    asyncio.run(main_basic(s3_bucket=s3_bucket, urls=urls))
    
    # Large scale example
    # asyncio.run(main_large_scale(s3_bucket_name=s3_bucket))
    
    # Comparison example
    # asyncio.run(compare_scrapers())