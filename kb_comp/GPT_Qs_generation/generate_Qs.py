#!/usr/bin/env python3
"""
script.py

1. Reads URLs from urls.txt (one per line).
2. Shuffles and processes them in batches of 20.
3. For each URL:
     a) Fetches the page's text via Crawl4AI (handles JavaScript).
     b) Sends that text to OpenAI's API to generate 2 medium‐difficulty questions and answers.
     c) Parses the model's JSON response (2 items: {question, answer}).
4. Saves everything to output.csv with columns: url, question, answer (all quoted).

"""

import os
import asyncio
import random
import csv
import json

import aiohttp
from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode, LXMLWebScrapingStrategy
from openai import AsyncOpenAI
from dotenv import load_dotenv

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
from crawl4ai.content_filter_strategy import PruningContentFilter

load_dotenv()


openai_api_key = os.getenv("OPENAI_API_KEY")
if not openai_api_key:
    raise RuntimeError("Please set the OPENAI_API_KEY environment variable before running.")

# Initialize the async OpenAI client
client = AsyncOpenAI(api_key=openai_api_key)

async def fetch_content(session: aiohttp.ClientSession, url: str) -> str | None:
    """
    Fetches the HTML at `url` and returns the visible text (via Crawl4AI).
    Returns None on errors.
    """
    try:
        # Enhanced browser configuration for JavaScript handling
        browser_config = BrowserConfig(
            headless=True,
            verbose=False,
            extra_args=[
                "--disable-gpu", 
                "--disable-dev-shm-usage", 
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
            ]
        )
        
        crawl_config = CrawlerRunConfig(
            # Use LXML for better performance (up to 20x faster than BeautifulSoup)
            scraping_strategy=LXMLWebScrapingStrategy(),
            cache_mode=CacheMode.BYPASS,  # Always get fresh content
            
            # Page settings
            word_count_threshold=10,
            wait_until="domcontentloaded",
            page_timeout=30000,  # 30 seconds
            delay_before_return_html=3,
            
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
        
        async with AsyncWebCrawler(config=browser_config) as crawler:
            result = await crawler.arun(url=url, config=crawl_config)
            
            if not result.success:
                print(f"[!] Failed to crawl {url}: {result.error_message}")
                return None
            
            # Get the cleaned text content, preferring markdown then cleaned_html
            text = result.markdown or result.cleaned_html or ""
            
            # Check if content seems meaningful (not just empty or error pages)
            if len(text.strip()) < 100:
                print(f"[!] Content too short ({len(text.strip())} chars) for {url}")
                print(f"[!] HTML length: {len(result.html) if result.html else 0}")
                print(f"[!] Status code: {result.status_code if hasattr(result, 'status_code') else 'N/A'}")
                return None
                
            return text
    except Exception as e:
        print(f"[!] Error fetching {url}: {e}")
        return None

async def generate_questions_and_answers(content: str) -> str | None:
    """
    Given the raw page text (`content`), calls OpenAI's ChatCompletion API
    to generate exactly 2 medium‐difficulty questions and answers in JSON format.
    Returns the raw JSON string from the model (e.g. '[{"question": "...", "answer":"..."} , {...}]'),
    or None on error.
    """
    # Truncate content if it's too long to avoid token limits
    max_content_chars = 8000  # Rough estimate for token limits
    if len(content) > max_content_chars:
        content = content[:max_content_chars] + "..."
    
    # We instruct the model to output a JSON array with exactly two objects.
    prompt = f"""You are a helpful assistant. Given the following content from a web page:

\"\"\"{content}\"\"\"

Summarize the key information from the textual content and generate exactly 2 medium‐difficulty questions and their answers based on SOLELY on this content.
Do NOT hallucinate or invent facts outside what's in that text. 
DO NOT ask on small insignificant details from the content. 
DO NOT ask about the content of the page itself, like "What is this page about?" or "What is the title of this page?".
DO NOT ask about the author or the date of publication.
DO NOT ask about the website or its purpose.
DO NOT ask about the structure of the content.
DO NOT ask about the source of the content.
DO NOT ask about the context of the content.
DO NOT ask about the images or media in the content.
DO NOT ask about cookies or other tracking mechanisms.
DO NOT ask about privacy and legal stuff.
Prefer HOW questions over WHAT questions, based on things in the content.
If you cannot generate two questions and answers based on the content, return an empty JSON array.

**Output JSON in this exact format** (no extra fields):
[
  {{ "question": "Question 1?", "answer": "Answer 1." }},
  {{ "question": "Question 2?", "answer": "Answer 2." }}
]

Each question should reference something actually in the content. Each answer should be correct based on the content. 
"""
    try:
        response = await client.chat.completions.create(
            model="gpt-4o",                         
            messages=[
                {
                    "role": "system",
                    "content": "You are a question-generator that strictly bases output on the provided text."
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=15000,                        
        )
        result = response.choices[0].message.content.strip()
        if not result:
            print(f"[!] OpenAI returned empty response!")
        return result
    except Exception as e:
        print(f"[!] OpenAI API error: {e}")
        return None

# ─── PROCESS A SINGLE URL ───────────────────────────────────────────────────────
async def process_url(
    semaphore: asyncio.Semaphore,
    session: aiohttp.ClientSession,
    url: str
) -> list[tuple[str, str, str]]:
    """
    1. Fetches the page text from `url`.
    2. Sends that text to OpenAI to get a JSON string of two Q&A pairs.
    3. Parses the JSON and returns a list of tuples: [(url, question, answer), ...] (length 2).
       If any step fails, returns an empty list for that URL.
    """
    async with semaphore:
        # 1) Fetch page content
        page_text = await fetch_content(session, url)
        if not page_text:
            return []

        # 2) Generate Q&A JSON from OpenAI
        qa_json_str = await generate_questions_and_answers(page_text)
        if not qa_json_str:
            return []

        # 3) Parse the JSON
        try:
            if not qa_json_str or qa_json_str.strip() == "":
                print(f"[!] Empty response from OpenAI for URL {url}")
                return []
            
            # Clean the response - remove markdown code block formatting if present
            cleaned_response = qa_json_str.strip()
            if cleaned_response.startswith("```json"):
                # Remove ```json from the beginning and ``` from the end
                lines = cleaned_response.split('\n')
                if lines[0].strip() == "```json":
                    lines = lines[1:]  # Remove first line
                if lines and lines[-1].strip() == "```":
                    lines = lines[:-1]  # Remove last line
                cleaned_response = '\n'.join(lines)
            elif cleaned_response.startswith("```"):
                # Handle cases where it might just be ``` without json
                lines = cleaned_response.split('\n')
                if lines[0].strip().startswith("```"):
                    lines = lines[1:]  # Remove first line
                if lines and lines[-1].strip() == "```":
                    lines = lines[:-1]  # Remove last line
                cleaned_response = '\n'.join(lines)
            
            qa_list = json.loads(cleaned_response)
            
            if not isinstance(qa_list, list):
                print(f"[!] OpenAI response is not a list for URL {url}: {type(qa_list)}")
                return []
                
            results: list[tuple[str, str, str]] = []
            for i, item in enumerate(qa_list):
                if not isinstance(item, dict):
                    print(f"[!] Item {i} is not a dict for URL {url}: {type(item)}")
                    continue
                    
                q = item.get("question", "").strip()
                a = item.get("answer", "").strip()
                if q and a:
                    results.append((url, q, a))
                else:
                    print(f"[!] Empty question or answer in item {i} for URL {url}: q='{q}', a='{a}'")
            
            return results
        except json.JSONDecodeError as parse_err:
            print(f"[!] JSON parsing error for URL {url}: {parse_err}")
            print(f"[!] Raw model output (first 500 chars):\n{qa_json_str[:500] if qa_json_str else 'None'}")
            return []
        except Exception as parse_err:
            print(f"[!] Unexpected parsing error for URL {url}: {parse_err}")
            print(f"[!] Raw model output:\n{qa_json_str}")
            return []

# ─── MAIN: READ, CHUNK, PARALLELIZE, OUTPUT ─────────────────────────────────────
async def main(max_urls: int = None, urls_file: str = "urls.txt", output_prefix='') -> None:
    # 1) Read URLs from file
    try:
        with open(urls_file, "r", encoding="utf-8") as f:
            urls = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        print("[!] Could not find urls.txt. Please create a file named urls.txt with one URL per line.")
        return

    if not urls:
        print("[!] urls.txt is empty.")
        return
    

    # 2) Shuffle them so each batch is random
    random.shuffle(urls)

    if max_urls:
        urls = urls[:max_urls]

    # 3) Set up an aiohttp session + a semaphore
    semaphore = asyncio.Semaphore(5)  # allows up to 5 concurrent tasks; adjust if needed
    async with aiohttp.ClientSession() as session:
        all_results: list[tuple[str, str, str]] = []

        # 4) Process in chunks of 20 URLs
        for i in range(0, len(urls), 20):
            chunk = urls[i : i + 20]
            print(f"→ Processing batch {i//20 + 1} (URLs {i+1}–{i+len(chunk)})...")
            tasks = [process_url(semaphore, session, url) for url in chunk]
            chunk_results = await asyncio.gather(*tasks)

            # chunk_results is a list of lists; flatten it
            for single_url_result in chunk_results:
                all_results.extend(single_url_result)

        # 5) Write out to CSV
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_file = f"{output_prefix}_output_{timestamp}.csv"
        print(f"→ Writing {len(all_results)} Q&A rows to {output_file}...")
        with open(output_file, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile, quoting=csv.QUOTE_ALL)
            writer.writerow(["url", "question", "answer"])
            for (url, question, answer) in all_results:
                writer.writerow([url, question, answer])

    print("✅ Done.")


if __name__ == "__main__":
    asyncio.run(main(max_urls=700, 
                     urls_file="twilio_com_urls.txt", 
                     output_prefix='twilio_com_Qs'))