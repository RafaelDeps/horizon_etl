import json
import os
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from loguru import logger
from prefect import flow, task

from src.adapters.sources.lattes_api_client import LattesApiClient
from src.adapters.sources.raw_store import JsonDownloadManifest
from src.core.logic.access_check_retry import (
    AccessCheckRetrySettings,
    access_check_retry_settings,
)
from src.core.logic.lattes_api_converter import convert_bundle
from src.core.logic.lattes_bundle import (
    is_curriculum_bundle,
    lattes_json_file_name,
    read_bundle,
    write_bundle,
)
from src.core.logic.lattes_generators import LattesListGenerator
from src.core.logic.portal_stop import PortalStop, portal_stop_settings
from src.core.logic.raw_rotation import (
    counts_line,
    download_counts,
    is_total_failure,
    plan_downloads,
    refresh_settings,
)
from src.core.ports.lattes_source import (  # noqa: F401  (re-exported)
    AccessCheckPage,
    CurriculumUnavailable,
    LattesDownloadError,
)
from src.core.ports.raw_store import IDownloadManifest
from src.flows.portal_stops import record_access_check_retry, record_portal_stop
from src.notifications.telegram import telegram_flow_state_handlers

LATTES_ID_RE = re.compile(r"(?<!\d)\d{16}(?!\d)")
DEFAULT_LATTES_PREFETCH_WORKERS = 3
LATTES_PREFETCH_ENABLED_ENV = "HORIZON_LATTES_PREFETCH"
LATTES_PREFETCH_WORKERS_ENV = "HORIZON_LATTES_DOWNLOAD_WORKERS"
# Attempts per curriculum and the sleep between them. The API client reads the
# same variables (contracts/lattes-api.md); the getters stay for the flow.
LATTES_DOWNLOAD_MAX_ATTEMPTS_ENV = "HORIZON_LATTES_DOWNLOAD_MAX_ATTEMPTS"
LATTES_DOWNLOAD_RETRY_SLEEP_S_ENV = "HORIZON_LATTES_DOWNLOAD_RETRY_SLEEP_S"
DEFAULT_LATTES_DOWNLOAD_MAX_ATTEMPTS = 2
DEFAULT_LATTES_DOWNLOAD_RETRY_SLEEP_S = 30
# Spec 043: a planning/measurement run downloads at most this many curricula.
LATTES_SAMPLE_ENV = "HORIZON_LATTES_SAMPLE"
MAX_LATTES_SAMPLE = 10
LATTES_API_CACHE = "lattes_api"
LattesDownloader = Callable[[str, str], None]


class LattesTotalFailure(RuntimeError):
    """At least one curriculum was attempted and none was downloaded (spec 043,
    FR-008): the phase ends Failed so the outage is not hidden."""


# from research_domain_lib.repository.researcher_repository import ResearcherRepository

# Mocking repository access for standalone flow execution if needed,
# but in real scenario this should inject the repo.
# For now, I'll assume we can get data.
# Since I cannot easily instantiate the real repository without DB connection in this "one-shot" agent,
# I'll create a task that *would* fetch from DB, but for now returns mock data or tries to use the repo if available.


def clean_lattes_json_output(output_dir: str) -> int:
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    removed_count = 0
    for json_file in output_path.glob("*.json"):
        json_file.unlink()
        removed_count += 1

    return removed_count


def is_lattes_prefetch_enabled() -> bool:
    value = os.environ.get(LATTES_PREFETCH_ENABLED_ENV)
    if value is None:
        return True

    return value.strip().lower() not in {"0", "false", "no", "off"}


def get_lattes_prefetch_workers() -> int:
    value = os.environ.get(LATTES_PREFETCH_WORKERS_ENV)
    if not value:
        return DEFAULT_LATTES_PREFETCH_WORKERS

    try:
        workers = int(value)
    except ValueError as exc:
        raise ValueError(f"{LATTES_PREFETCH_WORKERS_ENV} must be an integer") from exc

    if workers < 1:
        raise ValueError(f"{LATTES_PREFETCH_WORKERS_ENV} must be >= 1")

    return workers


def get_lattes_download_max_attempts() -> int:
    value = os.environ.get(LATTES_DOWNLOAD_MAX_ATTEMPTS_ENV)
    if not value:
        return DEFAULT_LATTES_DOWNLOAD_MAX_ATTEMPTS
    try:
        attempts = int(value)
    except ValueError as exc:
        raise ValueError(
            f"{LATTES_DOWNLOAD_MAX_ATTEMPTS_ENV} must be an integer"
        ) from exc
    if attempts < 1:
        raise ValueError(f"{LATTES_DOWNLOAD_MAX_ATTEMPTS_ENV} must be >= 1")
    return attempts


def get_lattes_download_retry_sleep_s() -> int:
    value = os.environ.get(LATTES_DOWNLOAD_RETRY_SLEEP_S_ENV)
    if not value:
        return DEFAULT_LATTES_DOWNLOAD_RETRY_SLEEP_S
    try:
        sleep_s = int(value)
    except ValueError as exc:
        raise ValueError(
            f"{LATTES_DOWNLOAD_RETRY_SLEEP_S_ENV} must be an integer"
        ) from exc
    if sleep_s < 0:
        raise ValueError(f"{LATTES_DOWNLOAD_RETRY_SLEEP_S_ENV} must be >= 0")
    return sleep_s


def collect_lattes_ids_from_list(list_path: str) -> List[str]:
    ids = []
    for line in Path(list_path).read_text().splitlines():
        match = LATTES_ID_RE.search(line)
        if match:
            ids.append(match.group(0))
    return ids


def api_downloader(lattes_id: str, directory: str) -> None:
    """The default ``LattesDownloader`` (spec 043): the nine API requests of one
    curriculum, then one bundle file ``<directory>/<id16>``, written only when
    every request worked. In a sample run it logs calls, bytes and seconds per
    curriculum (ids and counts only)."""
    started = time.monotonic()
    bundle = LattesApiClient().fetch(lattes_id)
    write_bundle(directory, bundle)
    if os.environ.get(LATTES_SAMPLE_ENV):
        logger.info(
            f"Lattes sample {lattes_id}: calls={bundle.calls} "
            f"bytes={bundle.bytes_received} "
            f"seconds={time.monotonic() - started:.1f}"
        )


def _download_lattes_to_cache(
    lattes_id: str, cache_dir: str, downloader: LattesDownloader
) -> None:
    downloader(lattes_id, cache_dir)

    cached_file = Path(cache_dir) / lattes_id
    if not cached_file.exists():
        raise LattesDownloadError(
            f"The downloader did not create the cache file for Lattes ID {lattes_id}"
        )
    if not is_curriculum_bundle(cached_file, lattes_id):
        cached_file.unlink()  # tried again on the next run (spec 023)
        raise AccessCheckPage(
            f"No curriculum was served for Lattes ID {lattes_id} " "(access check page)"
        )


def _note_access_check(
    exc: BaseException, lattes_id: str, access_checked: Optional[List[str]]
) -> None:
    if access_checked is not None and isinstance(exc, AccessCheckPage):
        access_checked.append(lattes_id)


class _NotTried(Exception):
    """Not requested: the portal was given up in this run (spec 024)."""


def _guarded(stop: Optional[PortalStop], task: Callable[..., None], *args) -> None:
    """Runs one curriculum request under the run's stop: none starts once the
    portal is given up, and every outcome counts towards it (a failure or the
    access check page is a failure)."""
    if stop is not None and stop.should_stop():
        raise _NotTried()
    try:
        task(*args)
    except Exception:
        if stop is not None:
            stop.record(False)
        raise
    if stop is not None:
        stop.record(True)


def prefetch_lattes_cache(
    lattes_ids: List[str],
    cache_dir: str,
    max_workers: int = DEFAULT_LATTES_PREFETCH_WORKERS,
    downloader: LattesDownloader | None = None,
    stop: Optional[PortalStop] = None,
    not_tried: Optional[List[str]] = None,
    access_checked: Optional[List[str]] = None,
) -> List[str]:
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")

    cache_path = Path(cache_dir)
    cache_path.mkdir(parents=True, exist_ok=True)

    seen_ids = set()
    missing_ids = []
    for lattes_id in lattes_ids:
        if lattes_id in seen_ids:
            continue
        seen_ids.add(lattes_id)

        if not (cache_path / lattes_id).exists():
            missing_ids.append(lattes_id)

    if not missing_ids:
        logger.info(f"All {len(seen_ids)} Lattes curricula are already cached.")
        return []

    if downloader is None:
        downloader = api_downloader

    worker_count = min(max_workers, len(missing_ids))
    logger.info(
        f"Prefetching {len(missing_ids)} missing Lattes curricula into "
        f"{cache_dir} with {worker_count} worker(s)."
    )

    skipped: List[str] = [] if not_tried is None else not_tried
    if worker_count == 1:
        failed_ids = []
        for lattes_id in missing_ids:
            try:
                _guarded(
                    stop,
                    _download_lattes_to_cache,
                    lattes_id,
                    str(cache_path),
                    downloader,
                )
            except _NotTried:
                skipped.append(lattes_id)
            except Exception as exc:
                logger.warning(
                    f"Failed to download Lattes {lattes_id}, skipping: {exc}"
                )
                failed_ids.append(lattes_id)
                _note_access_check(exc, lattes_id, access_checked)
        if failed_ids:
            logger.warning(
                f"Skipped {len(failed_ids)} curricula due to download errors: {failed_ids}"
            )
        _log_not_tried(skipped)
        return [
            lid for lid in missing_ids if lid not in failed_ids and lid not in skipped
        ]

    failed_ids = []
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = {
            executor.submit(
                _guarded,
                stop,
                _download_lattes_to_cache,
                lattes_id,
                str(cache_path),
                downloader,
            ): lattes_id
            for lattes_id in missing_ids
        }
        for future in as_completed(futures):
            lattes_id = futures[future]
            try:
                future.result()
            except _NotTried:
                skipped.append(lattes_id)
            except Exception as exc:
                logger.warning(
                    f"Failed to download Lattes {lattes_id}, skipping: {exc}"
                )
                failed_ids.append(lattes_id)
                _note_access_check(exc, lattes_id, access_checked)

    if failed_ids:
        logger.warning(
            f"Skipped {len(failed_ids)} curricula due to download errors: {failed_ids}"
        )
    _log_not_tried(skipped)
    return [lid for lid in missing_ids if lid not in failed_ids and lid not in skipped]


def _log_not_tried(ids: List[str]) -> None:
    if ids:
        logger.info(
            f"Not requested {len(ids)} curricula: the Lattes portal was given up "
            "in this run; they are tried first in the next one."
        )


def refresh_lattes_cache(
    lattes_ids: List[str],
    cache_dir: str,
    max_workers: int = DEFAULT_LATTES_PREFETCH_WORKERS,
    downloader: LattesDownloader | None = None,
    stop: Optional[PortalStop] = None,
    access_checked: Optional[List[str]] = None,
) -> Tuple[List[str], List[str], List[str]]:
    """Downloads cached curricula again (spec 023). Each download goes to an
    empty folder under ``cache/.refresh/``; the cached file is replaced only
    when the new one arrived, so a failed refresh keeps the previous copy
    (constitution, raw inputs rule). Returns (refreshed, failed, not_tried):
    the last ones were not requested because the portal was given up."""
    if not lattes_ids:
        return [], [], []
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    if downloader is None:
        downloader = api_downloader
    cache_path = Path(cache_dir)
    work = cache_path / ".refresh" / time.strftime("%Y%m%dT%H%M%S")
    work.mkdir(parents=True, exist_ok=True)

    def refresh_one(lattes_id: str) -> None:
        folder = work / lattes_id
        folder.mkdir(parents=True, exist_ok=True)
        downloader(lattes_id, str(folder))
        fresh = folder / lattes_id
        if not fresh.exists():
            raise LattesDownloadError(
                f"The downloader did not create the file for Lattes ID {lattes_id}"
            )
        if not is_curriculum_bundle(fresh, lattes_id):
            # The cached copy stays: the portal's access check page is not a
            # newer curriculum.
            raise AccessCheckPage(
                f"No curriculum was served for Lattes ID {lattes_id} "
                "(access check page)"
            )
        os.replace(fresh, cache_path / lattes_id)

    refreshed, failed, not_tried = [], [], []
    try:
        with ThreadPoolExecutor(
            max_workers=min(max_workers, len(lattes_ids))
        ) as executor:
            futures = {
                executor.submit(_guarded, stop, refresh_one, lid): lid
                for lid in lattes_ids
            }
            for future in as_completed(futures):
                lattes_id = futures[future]
                try:
                    future.result()
                    refreshed.append(lattes_id)
                except _NotTried:
                    not_tried.append(lattes_id)
                except Exception as exc:
                    logger.warning(
                        f"Failed to refresh Lattes {lattes_id}; keeping the cached "
                        f"copy: {exc}"
                    )
                    failed.append(lattes_id)
                    _note_access_check(exc, lattes_id, access_checked)
    finally:
        shutil.rmtree(cache_path / ".refresh", ignore_errors=True)
    _log_not_tried(not_tried)
    return sorted(refreshed), sorted(failed), sorted(not_tried)


def rotate_lattes_downloads(
    lattes_ids: List[str],
    cache_dir: str,
    manifest: IDownloadManifest,
    share: float,
    full: bool,
    max_workers: int = DEFAULT_LATTES_PREFETCH_WORKERS,
    downloader: LattesDownloader | None = None,
    retry: Optional[AccessCheckRetrySettings] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Dict[str, object]:
    """Spec 023: downloads the curricula missing from the cache plus the share
    of cached ones downloaded longest ago, and records the dates of the
    successful downloads in the manifest. Spec 025: the ones that got the
    access check page are asked again once, after a pause. Returns the
    download counts."""
    plan = plan_downloads(lattes_ids, manifest.dates(), share=share, full=full)
    plan = cap_to_sample(plan)
    if retry is None:
        retry = access_check_retry_settings()
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    cache_path = Path(cache_dir)
    failed: List[str] = []
    not_tried: List[str] = []
    checked: List[str] = []
    # Spec 024: one stop for the new and the refreshed curricula (same portal);
    # after 5 failures or access check pages in a row no request starts.
    stop = portal_stop_settings().for_source("lattes")
    if stop is not None:
        stop.start()
    if plan.new:
        prefetch_lattes_cache(
            plan.new,
            cache_dir,
            max_workers=max_workers,
            downloader=downloader,
            stop=stop,
            not_tried=not_tried,
            access_checked=checked,
        )
        for lattes_id in plan.new:
            if (cache_path / lattes_id).exists():
                manifest.record(lattes_id, now)
            elif lattes_id not in not_tried:
                failed.append(lattes_id)
    if plan.refresh:
        refreshed, refresh_failed, refresh_not_tried = refresh_lattes_cache(
            plan.refresh,
            cache_dir,
            max_workers=max_workers,
            downloader=downloader,
            stop=stop,
            access_checked=checked,
        )
        for lattes_id in refreshed:
            manifest.record(lattes_id, now)
        failed.extend(refresh_failed)
        not_tried.extend(refresh_not_tried)
    second = None
    if checked and retry.enabled and not (stop is not None and stop.stopped):
        second = _retry_access_checked(
            plan, checked, cache_dir, manifest, now, retry, downloader, stop, sleep
        )
        failed = [i for i in failed if i not in second["done"]]
        not_tried.extend(second["not_tried"])
    manifest.save()
    counts = download_counts(plan, failed, not_tried)
    if second is not None:
        counts["retried"] = len(second["ids"])
        counts["recovered"] = len(second["recovered"])
        counts["retried_ids"] = second["ids"]
    logger.info(counts_line("lattes", counts))
    if second is not None:
        record_access_check_retry(
            "lattes",
            {
                "source": "lattes",
                "pause_s": retry.pause_s,
                "workers": retry.workers,
                "retried": counts["retried"],
                "recovered": counts["recovered"],
                "not_tried": len(second["not_tried"]),
                "elapsed_s": second["elapsed_s"],
                "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            },
        )
    if stop is not None and stop.stopped:
        record_portal_stop("lattes", stop, counts)
    return counts


def _retry_access_checked(
    plan,
    checked: List[str],
    cache_dir: str,
    manifest: IDownloadManifest,
    now: str,
    retry: AccessCheckRetrySettings,
    downloader: LattesDownloader | None,
    stop: Optional[PortalStop],
    sleep: Callable[[float], None],
) -> Dict[str, object]:
    """Spec 025: one more request, after the pause, for each curriculum that
    got the access check page in the first pass; same caching rules and same
    stop, whose count of failures in a row carries over (research R2, R4).
    Returns the ids retried, the ones recovered, the ones not tried (stop)
    and the ones no longer failed (recovered or not tried)."""
    rejected = set(checked)
    new_ids = [i for i in dict.fromkeys(plan.new) if i in rejected]
    refresh_ids = [i for i in dict.fromkeys(plan.refresh) if i in rejected]
    ids = new_ids + refresh_ids
    logger.info(
        f"Retrying {len(ids)} Lattes curricula that got the access check page, "
        f"after {retry.pause_s / 60:g} min, with {retry.workers} worker(s): {ids}"
    )
    started = time.monotonic()
    if stop is not None:
        stop.wait(retry.pause_s)
    else:
        sleep(retry.pause_s)
    cache_path = Path(cache_dir)
    recovered: List[str] = []
    not_tried: List[str] = []
    if new_ids:
        prefetch_lattes_cache(
            new_ids,
            cache_dir,
            max_workers=retry.workers,
            downloader=downloader,
            stop=stop,
            not_tried=not_tried,
        )
        for lattes_id in new_ids:
            if (cache_path / lattes_id).exists():
                manifest.record(lattes_id, now)
                recovered.append(lattes_id)
    if refresh_ids:
        refreshed, _failed, refresh_not_tried = refresh_lattes_cache(
            refresh_ids,
            cache_dir,
            max_workers=retry.workers,
            downloader=downloader,
            stop=stop,
        )
        for lattes_id in refreshed:
            manifest.record(lattes_id, now)
        recovered.extend(refreshed)
        not_tried.extend(refresh_not_tried)
    logger.info(
        f"Second try for the access check page: {len(recovered)} of "
        f"{len(ids)} recovered"
    )
    return {
        "ids": sorted(ids),
        "recovered": sorted(recovered),
        "not_tried": sorted(not_tried),
        "done": set(recovered) | set(not_tried),
        "elapsed_s": round(time.monotonic() - started, 1),
    }


def lattes_sample_size() -> Optional[int]:
    """``HORIZON_LATTES_SAMPLE=N`` (an integer from 1 to 10) for a planning run
    that downloads only the first N curricula that need a download; anything
    else is logged and ignored."""
    raw = (os.environ.get(LATTES_SAMPLE_ENV) or "").strip()
    if not raw:
        return None
    try:
        size = int(raw)
    except ValueError:
        size = 0
    if not 1 <= size <= MAX_LATTES_SAMPLE:
        logger.warning(
            f"Ignoring {LATTES_SAMPLE_ENV}={raw!r}: expected an integer from 1 "
            f"to {MAX_LATTES_SAMPLE}."
        )
        return None
    return size


def cap_to_sample(plan):
    """The plan of a sample run: the first N of ``plan.to_download``."""
    size = lattes_sample_size()
    if size is None or len(plan.to_download) <= size:
        return plan
    new = plan.new[:size]
    refresh = plan.refresh[: size - len(new)]
    logger.info(
        f"Sample run: {len(new) + len(refresh)} of {len(plan.to_download)} "
        f"curricula will be downloaded ({LATTES_SAMPLE_ENV}={size})."
    )
    return type(plan)(new=new, refresh=refresh, reuse=plan.reuse)


def purge_old_html(old_cache_dir: str, stored_ids: List[str]) -> int:
    """Deletes the old HTML pages (scriptLattes era) ``cache/<id16>`` of every id whose bundle
    is stored (spec 043, research R5). An old copy stays until its new bundle
    exists (constitution, raw inputs rule)."""
    removed = 0
    for lattes_id in stored_ids:
        old = Path(old_cache_dir) / lattes_id
        if old.is_file():
            old.unlink()
            removed += 1
    if removed:
        logger.info(f"Removed {removed} old Lattes HTML copies from {old_cache_dir}")
    return removed


def write_lattes_json(
    cache_dir: str, output_dir: str, lattes_ids: List[str]
) -> Tuple[int, int]:
    """Converts the stored bundle of each listed id into its JSON file
    (``{index:02d}_{Name}_{id16}.json``, index = position in ``lattes.list``).
    A bundle that is not valid, or whose conversion fails, is logged by id and
    gets no file. Returns (files written, skipped)."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = skipped = 0
    for index, lattes_id in enumerate(lattes_ids):
        path = Path(cache_dir) / lattes_id
        if not path.exists():
            continue  # never downloaded: finish_lattes_listing reports it
        try:
            if not is_curriculum_bundle(path, lattes_id):
                raise ValueError("the stored bundle is not a complete curriculum")
            data = convert_bundle(read_bundle(path))
            name = (data.get("informacoes_pessoais") or {}).get("nome_completo", "")
            target = out / lattes_json_file_name(index, name, lattes_id)
            target.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            written += 1
        except Exception as exc:
            skipped += 1
            logger.warning(
                f"Lattes {lattes_id} not converted ({exc.__class__.__name__}): {exc}"
            )
    logger.info(f"converted lattes: files={written} skipped={skipped}")
    return written, skipped


@task
def get_researchers_from_db() -> List[Dict]:
    """
    Fetches researchers from the database.
    For this implementation, we will mock the return to ensure the flow runs
    without needing a live DB connection if the environment isn't fully set up for it,
    BUT the goal is to use the DB.
    Equality, let's try to mock it for the 'mock process' requested.
    """
    # In a real scenario:
    # repo = ResearcherRepository(db_session)
    # return repo.get_all()

    # Mock return for the scope of this task
    return [
        {"name": "Adilson Ribeiro Prado", "lattes_id": "3085491325255749"},
        {"name": "Adriana Padua Lovatte", "lattes_id": "7017732650864488"},
        {"name": "Adrianna Machado Meneguelli", "lattes_id": "5918972460759215"},
        {"name": "Adriano Marcio Sgrancio", "lattes_id": "6083976036911793"},
        {"name": "Alessandra Aguiar Vilarinho", "lattes_id": "7835886986453798"},
        {"name": "Alessandro Bermudes Gomes", "lattes_id": "4784366298051203"},
        {"name": "Alexander Jeferson Nassau Borges", "lattes_id": "5991774940350065"},
        {"name": "Alextian Bartholomeu Liberato", "lattes_id": "5443992982789294"},
        {"name": "Amarildo Mendes Lemos", "lattes_id": "9267167998031136"},
        {"name": "Ana Paula Klauck", "lattes_id": "2598750363094867"},
        {"name": "Augusto Cesar Machado Ramos", "lattes_id": "5802598567613054"},
        {"name": "Avelino Forechi Silva", "lattes_id": "9532091674793623"},
        {"name": "Bene Régis Figueiredo", "lattes_id": "2338034865356198"},
        {"name": "Bruno Cardoso Coutinho", "lattes_id": "8843799612871667"},
        {"name": "Bruno Ramos Gonzaga", "lattes_id": "2837721944606164"},
        {"name": "Carlos Lins Borges Azevedo", "lattes_id": "4748688094924740"},
        {"name": "Cassius Zanetti Resende", "lattes_id": "4261626566157032"},
        {"name": "Celio Proliciano Maioli", "lattes_id": "9321190078824486"},
        {"name": "Cristina Klippel Dominicini", "lattes_id": "7853087416950443"},
        {"name": "Daniel Cruz Cavalieri", "lattes_id": "9583314331960942"},
        {"name": "Daniel Ribeiro Trindade", "lattes_id": "5449301218431564"},
        {"name": "Danilo de Paula e Silva", "lattes_id": "9470331518728833"},
        {"name": "Dárcio Leitão Quintas", "lattes_id": "8017989819517663"},
        {"name": "Dennia Lúcia Goldner Schrock", "lattes_id": "6434498876583164"},
        {"name": "Dirceu Soares Júnior", "lattes_id": "5471356042256233"},
        {"name": "Edilson Luiz do Nascimento", "lattes_id": "7888526444943028"},
        {"name": "Eduardo Max Amaro Amaral", "lattes_id": "2192730100034417"},
        {"name": "Eduardo Peixoto Costa Rocha", "lattes_id": "8617069437130629"},
        {"name": "Eglalciane de Lyrio Tongo Castro", "lattes_id": "1286695973576604"},
        {"name": "Elika Capucho Delazare", "lattes_id": "1989148534910367"},
        {"name": "Elizangela Campos da Rosa Broetto", "lattes_id": "8401553194266093"},
        {"name": "Elton Siqueira Moura", "lattes_id": "7923759097083335"},
        {"name": "Emerson Atilio Birchler", "lattes_id": "6630084362240387"},
        {"name": "Emilene Coco dos Santos", "lattes_id": "1659053731594758"},
        {"name": "Emmanuel Marques Silva", "lattes_id": "8050663713027392"},
        {"name": "Ernani Leite Ribeiro Filho", "lattes_id": "8533403769344054"},
        {"name": "Fabiano Borges Ruy", "lattes_id": "2532510759040199"},
        {"name": "Fábio de Oliveira Lima", "lattes_id": "1245001920023849"},
        {"name": "Felipe Frechiani de Oliveira", "lattes_id": "1403241645360917"},
        {"name": "Fidelis Zanetti de Castro", "lattes_id": "2373180848461397"},
        {"name": "Filipe Wall Mutz", "lattes_id": "3123292310632540"},
        {"name": "Flavio Barcelos Braz da Silva", "lattes_id": "0082588377275398"},
        {"name": "Flávio Garcia Pereira", "lattes_id": "3794041743196202"},
        {"name": "Flávio Giraldeli Bianca", "lattes_id": "2045931062434335"},
        {"name": "Flávio Lopes da Silva", "lattes_id": "9857186681773709"},
        {"name": "Francisco de Assis Boldt", "lattes_id": "0385991152092556"},
        {"name": "Francisco José Casarim Rapchan", "lattes_id": "1844100532565640"},
        {"name": "Gabriel Tozatto Zago", "lattes_id": "8771088249434104"},
        {"name": "Geovane de Araujo Ceolin", "lattes_id": "2097843909201655"},
        {"name": "Geraldo Simonetti Bello", "lattes_id": "2171535044272850"},
        {"name": "Germana Sagrillo Moro", "lattes_id": "8223626264677830"},
        {"name": "Geruza Ferreira Martins", "lattes_id": "8819106413417445"},
        {"name": "Gilberto Neves Sudré Filho", "lattes_id": "7036261180355869"},
        {"name": "Gilmar Luiz Vassoler", "lattes_id": "4324881751736449"},
        {"name": "Giovani Freire Azeredo", "lattes_id": "0401735286340193"},
        {"name": "Giovani Zanetti Neto", "lattes_id": "2040429017342187"},
        {"name": "Guilherme Vicente Curcio", "lattes_id": "9252806100301931"},
        {"name": "Gustavo Maia de Almeida", "lattes_id": "2650921349694794"},
        {"name": "Helder Vago", "lattes_id": "5882342046354572"},
        {"name": "Hilário Tomaz Alves de Oliveira", "lattes_id": "8980213630090119"},
        {"name": "Hilario Seibel Junior", "lattes_id": "8155773475663050"},
        {"name": "Jefferson Oliveira Andrade", "lattes_id": "7138275599443632"},
        {"name": "Jefferson Ribeiro de Lima", "lattes_id": "8645994745413313"},
        {"name": "João Paulo Andrade Almeida", "lattes_id": "4332944687727598"},
        {"name": "João Vitor Ferreira Duque", "lattes_id": "4157383685655204"},
        {"name": "José Claudio Valbuza", "lattes_id": "4082164411182167"},
        {"name": "José Geraldo das Neves Orlandi", "lattes_id": "7801373864813681"},
        {"name": "Karin Satie Komati", "lattes_id": "9860697624155451"},
        {"name": "Kelly Assis de Souza Gazolli", "lattes_id": "0343732414150447"},
        {"name": "Kelly Pecinalli Dias", "lattes_id": "6420688575610064"},
        {"name": "Leandro Colombi Resendo", "lattes_id": "8108487234297364"},
        {"name": "Leandro Melo de Sá", "lattes_id": "8305654290439217"},
        {"name": "Leandro Vianna Silva Souza", "lattes_id": "6111852466319151"},
        {"name": "Leonardo Aguiar do Amaral", "lattes_id": "3747190706760201"},
        {"name": "Leonardo Azevedo Scardua", "lattes_id": "3651077981942079"},
        {"name": "Leonardo Matiazzi Corrêa", "lattes_id": "1879691887687737"},
        {"name": "Lucas Poubel Timm do Carmo", "lattes_id": "0811802207240146"},
        {"name": "Luciano Alves de Souza", "lattes_id": "1092573631336131"},
        {"name": "Luiz Alberto Pinto", "lattes_id": "3550111932609658"},
        {"name": "Maikon Chaider Silva Scaldaferro", "lattes_id": "5909044646841082"},
        {"name": "Marcelo Franco de Almeida", "lattes_id": "3326528545654268"},
        {
            "name": "Marco Antonio de Souza Leite Cuadros",
            "lattes_id": "8629256330944049",
        },
        {"name": "Marcos Paulo Kohler Caldas", "lattes_id": "6499650719150590"},
        {"name": "Marcos Simão Guimarães", "lattes_id": "1309219372857869"},
        {
            "name": "Marta Talitha Carvalho Freire Mendes",
            "lattes_id": "3770740577508464",
        },
        {"name": "Mateus Conrad Barcellos da Costa", "lattes_id": "9244741653857997"},
        {"name": "Maxwell Eduardo Monteiro", "lattes_id": "8831352516689445"},
        {"name": "Milainy Ludmila Santos Goulart", "lattes_id": "4538755343018125"},
        {"name": "Moises Savedra Omena", "lattes_id": "0059221043399777"},
        {"name": "Monalessa Perini Barcellos", "lattes_id": "8826584877205264"},
        {"name": "Nauvia Maria Cancelieri", "lattes_id": "7515984919866826"},
        {"name": "Pablo Rodrigues Muniz", "lattes_id": "4404912914498937"},
        {"name": "Paulo Cezar Camargo Guedes", "lattes_id": "5710836199570315"},
        {"name": "Paulo Sergio dos Santos Junior", "lattes_id": "8400407353673370"},
        {"name": "Rafael Emerick Zape de Oliveira", "lattes_id": "8365543719828195"},
        {"name": "Rafael Peixoto Derenzi Vivacqua", "lattes_id": "9741308000396752"},
        {"name": "Raphael Magalhães Gomes Moreira", "lattes_id": "6358999333136028"},
        {"name": "Reginaldo Barbosa Nunes", "lattes_id": "0301147577506989"},
        {"name": "Reginaldo Corteletti", "lattes_id": "3373905719716652"},
        {"name": "Renata Gomes de Jesus", "lattes_id": "1386809028095357"},
        {"name": "Renato Tannure Rotta de Almeida", "lattes_id": "6927212610032092"},
        {"name": "Renner Sartório Camargo", "lattes_id": "3539297708118726"},
        {"name": "Ricardo Ramos Costa", "lattes_id": "3570729284909193"},
        {
            "name": "Richard Junior Manuel Godinez Tello",
            "lattes_id": "3966230569744918",
        },
        {"name": "Rodrigo Fernandes Calhau", "lattes_id": "5553396597490044"},
        {"name": "Rodrigo Varejão Andreão", "lattes_id": "5589662366089944"},
        {"name": "Rogério Passos do Amaral Pereira", "lattes_id": "2592658166362342"},
        {"name": "Ronaldo Aparecida Marques", "lattes_id": "2269276436108008"},
        {"name": "Rosiane Ribeiro Rocha", "lattes_id": "7769380471199102"},
        {"name": "Rosilene de Sá Ribeiro", "lattes_id": "1985806708983534"},
        {"name": "Sâmela Pedrada Cardoso", "lattes_id": "4586755132358194"},
        {"name": "Saul da Silva Munareto", "lattes_id": "1484609457358730"},
        {"name": "Sebastiao Alves Carneiro", "lattes_id": "3789212516519179"},
        {"name": "Sérgio Nery Simões", "lattes_id": "0723238551725187"},
        {"name": "Tatiane Policário Chagas", "lattes_id": "1744803991048846"},
        {"name": "Thiago Chieppe Saquetto", "lattes_id": "4442796313166334"},
        {"name": "Thiago Meireles Paixão", "lattes_id": "2961730349897943"},
        {"name": "Vantuil Manoel Thebas", "lattes_id": "4206334178739043"},
        {"name": "Victorio Albani de Carvalho", "lattes_id": "6035323365313300"},
        {"name": "Vinicius Moura Marques", "lattes_id": "7513722036411244"},
        {"name": "Vinícius Secchin de Melo", "lattes_id": "0449903748898289"},
        {"name": "Vitor Faiçal Campana", "lattes_id": "4448287274372321"},
        {"name": "Wagner Kirmse Caldas", "lattes_id": "1629043689973681"},
        {"name": "Wagner Scopel Falcão", "lattes_id": "2924845095994521"},
        {"name": "Wallas Gusmão Thomas", "lattes_id": "7656611629494754"},
        {"name": "Érika de Andrade Silva Leal", "lattes_id": "5048394550720569"},
    ]


@task
def generate_list(researchers: List[Dict]) -> str:
    list_gen = LattesListGenerator()
    list_path = os.path.abspath(os.path.join("data", "lattes_run", "lattes.list"))
    os.makedirs(os.path.dirname(list_path), exist_ok=True)
    list_gen.generate_from_db(list_path, researchers)
    return list_path


@flow(name="Download Lattes Curricula", **telegram_flow_state_handlers())
def download_lattes_flow():
    base_dir = os.path.abspath("data")
    output_dir = os.path.join(base_dir, "lattes_json")
    old_cache_dir = os.path.abspath("cache")
    cache_dir = os.path.join(old_cache_dir, LATTES_API_CACHE)

    override_list_path = os.path.abspath("data/lattes_run/lattes.list")

    if os.path.exists(override_list_path):
        logger.info(f"Using override list file: {override_list_path}")
        list_path = override_list_path
    else:
        logger.info("Using DB researchers for list generation.")
        researchers = get_researchers_from_db()
        list_path = generate_list(researchers)

    lattes_ids = collect_lattes_ids_from_list(list_path)
    if not lattes_ids:
        raise ValueError(f"No valid 16-digit Lattes IDs found in {list_path}")
    logger.info(f"Preparing to download {len(lattes_ids)} Lattes curricula.")

    counts: Optional[Dict[str, object]] = None
    if is_lattes_prefetch_enabled():
        # Spec 023: missing curricula plus a rotating share of cached ones.
        share, full = refresh_settings()
        counts = rotate_lattes_downloads(
            lattes_ids,
            cache_dir,
            JsonDownloadManifest(cache_dir=cache_dir),  # data/raw/lattes/
            share,
            full,
            max_workers=get_lattes_prefetch_workers(),
        )
    else:
        logger.info(f"Lattes cache prefetch disabled by {LATTES_PREFETCH_ENABLED_ENV}.")

    stored = [lid for lid in lattes_ids if (Path(cache_dir) / lid).exists()]
    purge_old_html(old_cache_dir, stored)

    removed_jsons = clean_lattes_json_output(output_dir)
    if removed_jsons:
        logger.info(
            f"Removed {removed_jsons} stale Lattes JSON files from {output_dir}"
        )
    write_lattes_json(cache_dir, output_dir, lattes_ids)

    # Spec 043 (FR-008): after the JSON of the stored copies is written, a run
    # that attempted downloads and got none ends Failed, loud and non-critical.
    if counts is not None and is_total_failure(counts):
        attempted = counts["new"] + counts["refreshed"] + counts["failed"]
        message = (
            f"Lattes total failure: {attempted} attempted, 0 succeeded "
            f"(failed={counts['failed']} not_tried={counts.get('stopped', 0)}); "
            "later phases use the stored copies"
        )
        logger.error(message)
        raise LattesTotalFailure(message)


if __name__ == "__main__":
    download_lattes_flow()
