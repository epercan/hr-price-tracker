import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from tracker.i18n import t

RETRY_DELAY = 2


def download(session, chain, ref, day_dir, city, retries=3):
    if chain.raw_marker(ref, day_dir).exists():
        return False
    for attempt in range(1, retries + 1):
        try:
            r = session.get(ref.url, timeout=120)
            r.raise_for_status()
            break
        except Exception:
            if attempt == retries:
                raise
            time.sleep(RETRY_DELAY * attempt)
    chain.save_raw(r.content, ref, day_dir, city)
    return True


def fetch(chain, data_dir, city=None, days=14, workers=4):
    result = {"downloaded": 0, "skipped": 0, "failed": 0}
    refs = []
    for day in chain.available_dates()[-days:]:
        try:
            day_refs = [r for r in chain.discover(day)
                        if not city or r.store is None or r.store.city == city]
        except Exception as e:
            result["failed"] += 1
            print(t("day_error", day=day, error=e))
            continue
        print(t("day_files", day=day, count=len(day_refs)))
        refs.extend(day_refs)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(download, chain.session, chain, r,
                            data_dir / "raw" / chain.name / r.date.isoformat(), city): r
                for r in refs}
        for job in as_completed(jobs):
            try:
                result["downloaded" if job.result() else "skipped"] += 1
            except Exception as e:
                result["failed"] += 1
                print(t("file_error", name=jobs[job].filename, error=e))
    return result
