"""
Web crawler module using crawl4ai to fetch and process web content.
"""

from typing import List, Dict, Any
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig
from crawl4ai.markdown import DefaultMarkdownGenerator
import asyncio
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class DocumentCrawler:
    def __init__(self, base_url: str, max_depth: int = 3):
        self.base_url = base_url
        self.max_depth = max_depth
        self.browser_config = BrowserConfig(
            headless=True,
            stealth_mode=True,
            timeout=30
        )
        self.run_config = CrawlerRunConfig(
            max_depth=max_depth,
            follow_links=True,
            content_filters=["main", "article", "section"]  # Focus on main content areas
        )
        self.markdown_generator = DefaultMarkdownGenerator()
        
    async def crawl(self) -> List[Dict[str, Any]]:
        """
        Crawl the website starting from base_url and return processed documents.
        
        Returns:
            List[Dict[str, Any]]: List of documents with text content and metadata
        """
        logger.info(f"Starting crawl of {self.base_url}")
        
        crawler = AsyncWebCrawler(
            browser_config=self.browser_config,
            run_config=self.run_config
        )
        
        try:
            # Start the crawl
            results = await crawler.arun(self.base_url)
            
            # Process results into documents
            documents = []
            for result in results:
                # Convert HTML to clean markdown
                markdown_content = self.markdown_generator.generate(result.html)
                
                doc = {
                    "url": result.url,
                    "title": result.title,
                    "content": markdown_content,
                    "metadata": {
                        "crawl_time": result.timestamp,
                        "depth": result.depth
                    }
                }
                documents.append(doc)
                
            logger.info(f"Successfully crawled {len(documents)} pages")
            return documents
            
        except Exception as e:
            logger.error(f"Error during crawl: {str(e)}")
            raise
        finally:
            await crawler.aclose()

async def main():
    """Example usage"""
    crawler = DocumentCrawler("https://example.com")
    documents = await crawler.crawl()
    print(f"Crawled {len(documents)} documents")

if __name__ == "__main__":
    asyncio.run(main()) 