"""Logos - Crawl a list of domains and output the logo URL of each site as CSV.

Usage:
    python logos.py websites.csv > out.csv
    cat websites.csv | python logos.py -f -m > out.csv
"""

import csv
import asyncio
import argparse
import fileinput
import sys
import time
import json
import ssl
from collections import Counter
from collections.abc import Iterable # For type hints
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup, Tag
from typing import Any, NamedTuple # For type hints

class LogoResult(NamedTuple):
    """Outcome of crawling one domain."""
    domain: str             # Website domain
    logo_url: str | None    # URL where the logo could be located
    method: str | None      # Heuristic that found the logo
    status: str             # Status or name of the exception of the failed request
    favicon: str | None     # Optional favicon


def get_attr(tag: Tag, attr: str) -> str:
    """Return a tag attribute as a string, or "" if it is missing."""
    value = tag.get(attr)
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(value)
    # The attr in tag is a str
    return value


def find_jsonld_logo(soup: BeautifulSoup, base_url: str) -> str | None:
    """Return the first logo URL in the page's JSON-LD metadata, if it exists."""
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except ValueError:
            continue

        # The logo may be nested at any depth; walk the whole structure
        stack: list[Any] = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                logo = node.get("logo")
                if isinstance(logo, list) and logo:
                    logo = logo[0]
                if isinstance(logo, dict):
                    logo = logo.get("url") or logo.get("contentUrl")
                if isinstance(logo, str) and logo:
                    return urljoin(base_url, logo)
                stack.extend(node.values())
    return None


def get_img_url(img: Tag) -> str:
    """Return the image's URL, or "" if it has none."""
    for attr in ("src", "data-src", "data-lazy-src", "data-original"):
        value = get_attr(img, attr).strip()
        if value and not value.startswith("data:"):
            return value
    return ""

def get_img_context(img: Tag) -> str:
    """Join the descp. attr. of an image and its two nearest ancestors."""
    tags = [img, *list(img.parents)[:2]]
    attrs = ("class", "id", "alt", "title", "aria-label")
    return " ".join(get_attr(tag, attr) for tag in tags for attr in attrs)


def looks_like_logo(img: Tag, src: str) -> bool:
    """Check that the image's context or filename has "logo" and not a restricted word."""
    filename = src.split("?")[0].rsplit("/", 1)[-1]
    text = f"{get_img_context(img)} {filename}".lower()
    
    # Words suggesting an image is someone else's logo (client lists, badges, social icons)
    NOT_LOGO = ("logos", "customer", "partner", "sponsor", "badge", "certified", "social")
    
    return "logo" in text and not any(word in text for word in NOT_LOGO)


def find_logo(soup: BeautifulSoup, base_url: str) -> tuple[str, str] | None:
    """Heuristics that return the page's logo as `(absolute_url, method)`, or None."""
    # 1. Try JSON-LD (accepts any logo key)
    jsonld = find_jsonld_logo(soup, base_url)
    if jsonld:
        return jsonld, "json-ld"

    # 2. Try images that look like a logo, header/nav ones first
    candidates = [*soup.select("header img, nav img"), *soup.find_all("img")]
    for img in candidates:
        img_src = get_img_url(img)
        if img_src and looks_like_logo(img, img_src):
            return urljoin(base_url, img_src), "img"

    # 3. Try header image linking to homepage (lacks the word "logo")
    for img in soup.select('header a[href="/"] img, nav a[href="/"] img'):
        img_src = get_img_url(img)
        if img_src:
            return urljoin(base_url, img_src), "home-link"

    # 4. Try og:image
    tag = soup.select_one('meta[property="og:image"]')
    if tag:
        value = get_attr(tag, "content")
        if value:
            return urljoin(base_url, value), "og:image"

    return None


def find_favicon(soup: BeautifulSoup, base_url: str) -> str | None:
    """Return the favicon's absolute URL, or None if the page declares none."""
    # 1. Try apple-touch-icon (higher resolution)
    tag = soup.select_one('link[rel~="apple-touch-icon"]')
    if tag:
        value = get_attr(tag, "href")
        if value:
            return urljoin(base_url, value)

    # 2. Try favicon
    icon = soup.select_one('link[rel~="icon"]')
    if icon:
        href = get_attr(icon, "href") 
        if href:
            return urljoin(base_url, href)
    
    return None


async def fetch_one(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    domain: str,
    *,
    verbose: bool,
) -> LogoResult:
    """Fetch a domain's homepage and look for its logo and favicon."""
    if verbose:
        eprint(f"Fetching for {domain}:")
    
    error: Exception | None = None
    async with sem:
        for url in (f"https://{domain}", f"https://www.{domain}", f"http://{domain}"):
            try:
                response = await client.get(url, follow_redirects=True)
                response.raise_for_status()
                error = None
                break
            except (httpx.TransportError, ssl.SSLError) as exc:
                # Connection, TLS or timeout problem; try the next URL
                error = exc
            except httpx.HTTPStatusError as exc:
                error = exc
                # Only server errors (5xx) are worth trying the next URL
                if exc.response.status_code < 500:
                    break
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                # Anything else (too many redirects or bad domain); give up
                error = exc
                break

    if error is not None:
        status = type(error).__name__
        if isinstance(error, httpx.HTTPStatusError):
            status = f"HTTP {error.response.status_code}"
        return LogoResult(
                domain=domain, 
                logo_url=None, 
                method=None, 
                status=status, 
                favicon=None
            )
   
    try:
        soup = BeautifulSoup(response.text, "html.parser") 
        logos = find_logo(soup, str(response.url))
        # A malformed favicon URL shouldn't discard a found logo
        try:
            favicon = find_favicon(soup, str(response.url))
        except ValueError:
            favicon = None
    except ValueError:
        return LogoResult(
                domain=domain, 
                logo_url=None, 
                method=None, 
                status="ParseError", 
                favicon=None
            )

    if logos is None:
        return LogoResult(
                domain=domain, 
                logo_url=None, 
                method=None, 
                status="NoLogo", 
                favicon=favicon
            )
    else:
        (url, mthd) = logos
        return LogoResult(
                domain=domain,
                logo_url=url,
                method=mthd,
                status="OK", 
                favicon=favicon
            )


async def crawler(
    domains: Iterable[str], *, concurrency: int, verbose: bool
) -> list[LogoResult]:
    """Crawl all domains, at most `concurrency` at a time."""
    eprint("Domain crawling started")
    sem = asyncio.Semaphore(concurrency)
    headers = {"User-Agent": "logo-crawler/0.1 (practice project)"}
    TIMEOUT = httpx.Timeout(10.0, connect=5.0)
    limits = httpx.Limits(max_connections=concurrency)
    async with httpx.AsyncClient(timeout=TIMEOUT, headers=headers, limits=limits) as client:
        return await asyncio.gather(*(fetch_one(client, sem, d, verbose=verbose) for d in domains))


def eprint(*args: object, **kwargs: Any) -> None:
    """Print to STDERR, keeping STDOUT clean for the CSV output."""
    print(*args, file=sys.stderr, **kwargs)


async def main(
    file: str,
    *,
    concurrency: int,
    input_header: bool,
    verbose: bool,
    favicons: bool,
    metrics: bool,
) -> None:
    """Read the domains, crawl them and write the results as CSV to STDOUT."""
    eprint("Logo crawler started")
    domains: list[str] = []
    skip_first = True
    for line in fileinput.input(files=file, encoding="utf-8"):
        if input_header and skip_first:
            skip_first = False
            continue
        l = line.strip()
        # Line is empty; skip it
        if not l:
            continue
        domains.append(l)

    results = await crawler(domains, concurrency=concurrency, verbose=verbose)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    status_counts: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()
    for e in results:
        status_counts[e.status] += 1
        if e.method is not None:
            method_counts[e.method] += 1

        row: list[str | None] = [e.domain, e.logo_url]
        if favicons:
            row.append(e.favicon)

        writer.writerow(row)
       
        if verbose:
            eprint(e.domain, e.status, e.method)

    def count_eprint(count: Counter[str], title: str) -> None:
        """Print a titled list of counts, most common first."""
        eprint(f"\n{title}")
        for name, i in count.most_common():
            eprint(f"{name} {i}") 
    
    if metrics:
        count_eprint(status_counts, "Status #")
        count_eprint(method_counts, "Method #")


if __name__ == '__main__':
    # Start timer
    start_time = time.time()

    # Argument parser for handling STDIN and STDOUT
    parser = argparse.ArgumentParser(
            prog='LogoCrawler',
            description='A program that crawls a list of websites and outputs their logo URLs')
    parser.add_argument('filename', nargs='?', default='-', help='The input file with the list of domains')
    parser.add_argument('-c', '--concurrency', type=int, default=50, help='Concurrent requests')
    parser.add_argument('--header', action='store_true', help='Identify if the input has a header for the columns')
    parser.add_argument('-v', '--verbose', action='store_true', help='Enable verbose output')
    parser.add_argument('-f', '--favicons', action='store_true', help='Include a favicon column')
    parser.add_argument('-m', '--metrics', action='store_true', help='Enable metrics output')

    args = parser.parse_args()
    if args.concurrency < 1:
        parser.error("Concurrency should be at least 1")

    asyncio.run(main(
                args.filename, 
                concurrency=args.concurrency, 
                input_header=args.header, 
                verbose=args.verbose, 
                favicons=args.favicons,
                metrics=args.metrics
            ))
    eprint(f"\nCrawling finished in {(time.time() - start_time):.2f} s")

