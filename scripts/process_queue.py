import sys
import os
import argparse
import time
import signal
import traceback
try:
    from datetime import UTC
except ImportError:  # Python 3.9 compatibility
    from datetime import timezone

    UTC = timezone.utc

from datetime import datetime

from scripts.config import data_dir
from scripts.config import project_root

# Ensure project root is on PYTHONPATH
ROOT = project_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.db import (
    DB_PATH as QUEUE_DB_PATH,
    get_connection,
    mark_queue_processing,
    mark_queue_done,
    mark_queue_failed,
    add_urls_to_queue,
    reset_processing_queue_items,
    create_table
)
from scripts.source_adapter import fetch_listing_text, validate_listing_url
from scripts.source_adapter import validate_search_url, discover_listing_urls_paginated
from scripts.ingest import ingest_text

# Constants
LOCK_PATH = data_dir() / "process_queue.lock"
DEFAULT_LIMIT = 20
MAX_CONSECUTIVE_FAILURES = 15

# Global shutdown flag for clean exit on signals
shutdown_requested = False

def log(msg: str):
    ts = datetime.now(UTC).isoformat(timespec="seconds")
    print(f"[{ts}] {msg}")

def signal_handler(signum, frame):
    global shutdown_requested
    log(f"Received signal {signum}. Shutting down gracefully...")
    shutdown_requested = True

def _pid_is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True

def acquire_lock() -> bool:
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w", encoding="utf-8") as lock_file:
            lock_file.write(str(os.getpid()))
        return True
    except FileExistsError:
        try:
            existing_pid = int(LOCK_PATH.read_text(encoding="utf-8").strip())
            if not _pid_is_running(existing_pid):
                log(f"Stale lock found (PID {existing_pid} not running). Removing.")
                LOCK_PATH.unlink()
                return acquire_lock()
        except Exception:
            try:
                LOCK_PATH.unlink()
                return acquire_lock()
            except Exception:
                pass
        return False

def release_lock():
    try:
        if LOCK_PATH.exists() and LOCK_PATH.read_text(encoding="utf-8").strip() == str(os.getpid()):
            LOCK_PATH.unlink()
    except Exception:
        pass

def load_pending_items(conn, limit):
    cur = conn.cursor()
    # Only process items explicitly marked as 'pending'
    cur.execute(
        """
        SELECT id, url, retry_count
        FROM ingest_queue
        WHERE status = 'pending'
        ORDER BY created_at ASC
        LIMIT ?
        """,
        (limit,),
    )
    return cur.fetchall()

def process_item(conn, row, page=None, dry_run=False):
    row_id, url, retry_count = row
    log(f"Processing id={row_id} url={url} retry={retry_count}")

    if dry_run:
        log(f"DRY RUN: skipping {url}")
        return True, None

    mark_queue_processing(row_id, conn=conn)

    is_listing = validate_listing_url(url)
    is_search = validate_search_url(url)

    if is_listing:
        log("Type: LISTING")
        text = fetch_listing_text(url, page=page)
        if not text or len(text.strip()) < 50:
            raise ValueError("Empty or too short text extracted")
        
        summary = ingest_text(raw_text=text, url=url, conn=conn)
        if summary.get("processed", 0) == 0:
            raise ValueError("No listings stored during ingestion")
        
        case_number = summary.get("case_numbers")[0] if summary.get("case_numbers") else None
        return True, case_number

    elif is_search:
        log("Type: SEARCH")
        # Currently discover_listing_urls_paginated creates its own browser.
        # We process search URLs but they don't benefit from browser reuse yet.
        discovered, pages = discover_listing_urls_paginated(url, max_pages=3)
        log(f"Discovered {len(discovered)} urls across {pages} pages")
        
        added = add_urls_to_queue(discovered, conn=conn)
        log(f"Enqueued {added} new listing URLs")
        return True, None

    else:
        raise ValueError(f"URL is neither a valid listing nor search: {url}")

def run_batch(args, conn):
    limit = 999999 if args.all else args.limit
    rows = load_pending_items(conn, limit)
    
    if not rows:
        return 0, 0, 0

    log(f"Starting batch of {len(rows)} items")
    
    success_count = 0
    failed_count = 0
    consecutive_failures = 0
    
    playwright_context = None
    browser = None
    page = None

    try:
        # Initialize browser only if we have listings to process
        has_listings = any(validate_listing_url(r[1]) for r in rows)
        
        if has_listings and not args.dry_run:
            from playwright.sync_api import sync_playwright
            playwright_context = sync_playwright()
            pw = playwright_context.__enter__()
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()

        for row in rows:
            if shutdown_requested:
                break
            
            row_id, url, retry_count = row
            try:
                success, case_number = process_item(conn, row, page=page, dry_run=args.dry_run)
                if success:
                    if not args.dry_run:
                        mark_queue_done(row_id, case_number=case_number, conn=conn)
                    success_count += 1
                    consecutive_failures = 0
                    log(f"Done id={row_id}")
            except Exception as e:
                err_msg = f"{type(e).__name__}: {str(e)}"
                log(f"Failed id={row_id} error={err_msg}")
                if not args.dry_run:
                    mark_queue_failed(row_id, err_msg, conn=conn)
                
                failed_count += 1
                consecutive_failures += 1
                
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    log(f"Aborting batch after {consecutive_failures} consecutive failures.")
                    break
                    
    finally:
        if browser:
            browser.close()
        if playwright_context:
            playwright_context.__exit__(None, None, None)
            
    return success_count, failed_count, len(rows)

def main():
    parser = argparse.ArgumentParser(description="Canonical Queue Worker")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="Max items to process in one batch")
    parser.add_argument("--all", action="store_true", help="Process all pending items")
    parser.add_argument("--dry-run", action="store_true", help="Do not modify DB or fetch URLs")
    
    args = parser.parse_args()

    # Signals
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    if not acquire_lock():
        print("Another queue worker is already running. Exiting.")
        sys.exit(0)

    try:
        log(f"Worker started (limit={args.limit}, all={args.all}, dry_run={args.dry_run})")

        create_table()
        conn = get_connection()
        
        # Reset any items that were left in 'processing' state from a previous crashed run
        reset_count = reset_processing_queue_items(conn=conn)
        if reset_count > 0:
            log(f"Reset {reset_count} stuck items from 'processing' to 'pending'.")
        
        try:
            success, failed, total = run_batch(args, conn)
            if total > 0:
                log(f"Run finished: success={success}, failed={failed}, total={total}")
            else:
                log("Queue is empty.")
        except Exception as e:
            log(f"Critical error: {e}")
            traceback.print_exc()
            sys.exit(1)
        finally:
            conn.close()
    finally:
        release_lock()
        log("Worker stopped.")

if __name__ == "__main__":
    try:
        main()
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code not in {0, None}:
            notify_worker_crash("queue", reason="system_exit", db_path=QUEUE_DB_PATH, exit_code=code)
        raise
    except Exception as exc:
        notify_worker_crash("queue", reason="unhandled_exception", db_path=QUEUE_DB_PATH, exit_code=1, exc=exc)
        raise SystemExit(1)
