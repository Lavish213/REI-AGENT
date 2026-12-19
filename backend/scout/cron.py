import os
import time
import schedule
from datetime import datetime, timezone
from dotenv import load_dotenv
from loguru import logger

load_dotenv()

from backend.lib.db import (
    upsert_property,
    insert_lead,
    get_lead_by_property,
    get_property_by_apn,
    merge_with_stored,
    get_property_source_labels,
    record_property_source,
    list_delta,
)
from backend.alerts.formatter import format_change_alert
from backend.scout.sources import may_create_leads
from backend.scout.trustee_notices import run_trustee_notices
from backend.scout.parser import parse_csv
from backend.scout.scorer import score_properties
from backend.alerts.formatter import format_lead_alert
from backend.alerts.sms import send_sms
from backend.scout.expired import run_expired_scraper
from backend.scout.rss_scraper import run_rss_scraper
from backend.scout.social_scraper import run_social_scraper
from backend.scout.crmls_scraper import run_crmls_scraper
from backend.alerts.drip import run_daily_drip_triggers


DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "data")
MIN_ALERT_SCORE = int(os.environ.get("MIN_DISTRESS_SCORE_FOR_ALERT", 75))
ALERT_PHONE = os.environ.get("ALERT_PHONE", "")
INTERVAL_HOURS = int(os.environ.get("SCOUT_CRON_INTERVAL_HOURS", 6))


def _get_latest_csv() -> str | None:
    if not os.path.exists(DATA_DIR):
        logger.warning("data dir not found: {}", DATA_DIR)
        return None
    csvs = [
        f for f in os.listdir(DATA_DIR)
        if f.endswith(".csv")
    ]
    if not csvs:
        logger.warning("no CSV files found in {}", DATA_DIR)
        return None
    csvs.sort(reverse=True)
    return os.path.join(DATA_DIR, csvs[0])


def source_label_for(path: str | None, kind: str = "csv") -> str | None:
    if not path:
        return None
    name = os.path.splitext(os.path.basename(path))[0].strip().lower()
    return f"{kind}:{name}" if name else None


def merge_stored_rows(rows: list[dict], source_label: str | None = None) -> list[dict]:
    merged = []
    for row in rows:
        try:
            stored = get_property_by_apn(row.get("apn")) if row.get("apn") else None
        except Exception as error:
            logger.warning("scout_stored_lookup_failed type={}", type(error).__name__)
            stored = None
        labels = set()
        if stored and stored.get("id"):
            try:
                labels = get_property_source_labels(stored["id"])
            except Exception as error:
                logger.warning("scout_source_lookup_failed type={}", type(error).__name__)
        delta = list_delta(stored, row, labels, source_label)
        out = merge_with_stored(row, stored)
        if source_label:
            out["_source_label"] = source_label
            out["source_count"] = max(len(labels | {source_label}), 1)
        out["last_delta"] = delta
        merged.append(out)
    return merged


def save_source(prop: dict, property_id: str) -> None:
    label = prop.get("_source_label")
    if not label:
        return
    try:
        record_property_source(property_id, label, prop.get("distress_type"))
    except Exception as error:
        logger.warning("scout_source_save_failed type={}", type(error).__name__)


def send_change_alert(prop: dict) -> bool | None:
    if not ALERT_PHONE or prop.get("last_delta") not in ("stacked", "status_changed"):
        return None
    try:
        return bool(send_sms(to=ALERT_PHONE, body=format_change_alert(prop)))
    except Exception as error:
        logger.warning("scout_change_alert_failed type={}", type(error).__name__)
        return False


def run_scout() -> dict:
    from backend.lib import db
    report = {'status': 'ok', 'upserted': 0, 'leads_confirmed': 0, 'alerts_accepted': 0, 'change_alerts_accepted': 0, 'alerts_failed': 0, 'record_errors': 0, 'contact_errors': 0}
    csv_path = _get_latest_csv()
    if not csv_path:
        return {**report, 'status': 'unconfigured'}
    scored = score_properties(merge_stored_rows(parse_csv(csv_path), source_label_for(csv_path)))
    if not scored:
        return {**report, 'status': 'empty'}
    for original in scored:
        prop = dict(original)
        try:
            property_id = upsert_property(prop)
            if not property_id or prop.get('id') != property_id:
                raise RuntimeError('Property persistence unconfirmed')
            report['upserted'] += 1
            save_source(prop, property_id)
            existing_lead = get_lead_by_property(property_id)
            if not existing_lead and not may_create_leads('csv_propwire', would_have=f"lead for apn={prop.get('apn')}"):
                continue
            if existing_lead or prop['distress_score'] < MIN_ALERT_SCORE:
                if existing_lead or prop['distress_score'] >= MIN_ALERT_SCORE // 2:
                    changed = send_change_alert(prop)
                    if changed is not None:
                        report['change_alerts_accepted' if changed else 'alerts_failed'] += 1
                continue
            lead_id = insert_lead(property_id)
            if not lead_id:
                raise RuntimeError('Lead persistence unconfirmed')
            report['leads_confirmed'] += 1
        except Exception as error:
            report['record_errors'] += 1
            logger.warning('scout_record_failed type={}', type(error).__name__)
            continue
        csv_phone = prop.pop('_owner_phone', None)
        prop.pop('_owner_phone_2', None)
        csv_email = prop.pop('_owner_email', None)
        if csv_phone or csv_email:
            try:
                db.store_imported_lead_contacts(lead_id, csv_phone, csv_email)
            except Exception as error:
                report['contact_errors'] += 1
                logger.warning('scout_contact_failed type={}', type(error).__name__)
        if ALERT_PHONE:
            try:
                accepted = send_sms(to=ALERT_PHONE, body=format_lead_alert(prop))
            except Exception as error:
                accepted = False
                logger.warning('scout_alert_failed type={}', type(error).__name__)
            report['alerts_accepted' if accepted else 'alerts_failed'] += 1
        try:
            from backend.alerts.speed_to_lead import run_speed_to_lead
            run_speed_to_lead(lead_id)
        except Exception as error:
            logger.warning('scout_speed_to_lead_failed type={}', type(error).__name__)
        if os.environ.get('REALESTATEAPI_KEY'):
            try:
                from backend.lib.batchdata import enrich_lead_realestateapi
                enrich_lead_realestateapi(lead_id)
            except Exception as error:
                logger.warning('scout_enrichment_failed type={}', type(error).__name__)
    if report['record_errors'] or report['contact_errors'] or report['alerts_failed']:
        report['status'] = 'partial'
    logger.info('scout_run_result result={}', report)
    return report


TAX_LEAD_MIN_SCORE = int(os.environ.get("TAX_LEAD_MIN_SCORE", 55))


def _merge_known_signals(prop: dict, known: dict | None) -> dict:
    if not known:
        return prop
    merged = {key: value for key, value in known.items() if value is not None}
    merged.update({key: value for key, value in prop.items() if value is not None})
    return merged


def run_tax_scraper() -> dict:
    from backend.lib import db
    from backend.scout.tax_scraper import scrape_tax_delinquent
    report = {'status': 'ok', 'scraped': 0, 'upserted': 0, 'viable': 0, 'leads_confirmed': 0, 'record_errors': 0}
    scraped = scrape_tax_delinquent()
    report['scraped'] = len(scraped)
    if not scraped:
        report['status'] = 'empty'
        logger.info('tax_scraper_run_result result={}', report)
        return report
    try:
        known = db.get_properties_by_apns([prop['apn'] for prop in scraped])
    except Exception as error:
        known = {}
        logger.warning('tax_scraper_known_lookup_failed type={}', type(error).__name__)
    merged = [_merge_known_signals(prop, known.get(prop['apn'])) for prop in scraped]
    for prop in score_properties(merged, lookup_comps=False):
        try:
            property_id = upsert_property(prop)
            if not property_id or prop.get('id') != property_id:
                raise RuntimeError('Property persistence unconfirmed')
            report['upserted'] += 1
            if not prop.get('deal_viable'):
                continue
            report['viable'] += 1
            if prop['distress_score'] < TAX_LEAD_MIN_SCORE or get_lead_by_property(property_id):
                continue
            source_key = 'sjgov_tax_auction' if prop.get('auction_date') else 'sjgov_tax_default'
            if not may_create_leads(source_key, would_have=f"lead for apn={prop.get('apn')}"):
                continue
            lead_id = insert_lead(property_id)
            if not lead_id:
                raise RuntimeError('Lead persistence unconfirmed')
            report['leads_confirmed'] += 1
        except Exception as error:
            report['record_errors'] += 1
            logger.warning('tax_scraper_record_failed type={}', type(error).__name__)
            continue
        if os.environ.get('REALESTATEAPI_KEY'):
            try:
                from backend.lib.batchdata import enrich_lead_realestateapi
                enrich_lead_realestateapi(lead_id)
            except Exception as error:
                logger.warning('tax_scraper_enrichment_failed type={}', type(error).__name__)
    if report['record_errors']:
        report['status'] = 'partial'
    logger.info('tax_scraper_run_result result={}', report)
    return report


def _safe(fn):
    def wrapped():
        try:
            fn()
        except Exception as e:
            logger.error("scheduler job failed fn={} error_type={}", fn.__name__, type(e).__name__)
    return wrapped


def start_scheduler() -> None:
    logger.info("starting scout scheduler every {} hours", INTERVAL_HOURS)
    schedule.every(INTERVAL_HOURS).hours.do(_safe(run_scout))
    schedule.every().day.at("07:00").do(_safe(run_expired_scraper))
    schedule.every().day.at("06:00").do(_safe(run_rss_scraper))
    schedule.every().day.at("07:00").do(_safe(run_social_scraper))
    schedule.every().day.at("07:00").do(_safe(run_crmls_scraper))
    schedule.every().monday.at("04:23").do(_safe(run_tax_scraper))
    schedule.every().day.at("08:00").do(_safe(run_daily_drip_triggers))
    schedule.every().day.at("06:30").do(_safe(run_trustee_notices))
    _safe(run_scout)()
    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    start_scheduler()


def run_scout_cycle() -> None:
    logger.info('scout_cycle starting')
    for source in (run_scout, run_rss_scraper, run_expired_scraper, run_social_scraper, run_crmls_scraper):
        try:
            source()
        except Exception as error:
            logger.warning('scout_source_failed source={} type={}', source.__name__, type(error).__name__)
    logger.info('scout_cycle complete')
