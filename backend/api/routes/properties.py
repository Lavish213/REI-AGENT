import io

from fastapi import APIRouter, HTTPException, Query, UploadFile, File
from fastapi.concurrency import run_in_threadpool
from loguru import logger
from backend.lib.db import (
    get_properties_by_score,
    get_new_properties_since,
    get_property_by_id,
    upsert_property,
)

router = APIRouter()


@router.get("/properties")
async def list_properties(
    min_score: int = Query(default=0),
    hours: int = Query(default=0),
    status: str = Query(default=""),
    limit: int = Query(default=100),
):
    if hours > 0:
        properties = get_new_properties_since(hours)
    else:
        properties = get_properties_by_score(min_score)

    if status:
        properties = [p for p in properties if p.get("status") == status]

    properties = properties[:limit]
    logger.info("list_properties count={}", len(properties))
    return {"properties": properties, "count": len(properties)}


@router.get("/properties/{property_id}")
async def get_property(property_id: str):
    prop = get_property_by_id(property_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")
    return prop


@router.patch("/properties/{property_id}/status")
async def update_property_status(property_id: str, status: str):
    from backend.lib.db import _get_client
    client = _get_client()
    client.table("properties").update({"status": status}).eq("id", property_id).execute()
    logger.info("property status updated id={} status={}", property_id, status)
    return {"success": True, "property_id": property_id, "status": status}


@router.post("/properties/{property_id}/comps")
async def trigger_comps(property_id: str):
    prop = get_property_by_id(property_id)
    if not prop:
        raise HTTPException(status_code=404, detail="Property not found")

    from backend.comps.redfin import get_comps
    from backend.comps.calculator import arv_is_publishable, calculate_arv
    from backend.lib.db import update_property_arv

    comps = get_comps(
        address=prop.get("address", ""),
        city=prop.get("city", ""),
        state=prop.get("state", "CA"),
        beds=prop.get("beds"),
        baths=prop.get("baths"),
        sqft=prop.get("sqft"),
    )

    result = calculate_arv(comps, prop.get("sqft"))

    if arv_is_publishable(result):
        update_property_arv(
            property_id,
            result["arv"],
            result["mao"],
            result["confidence"],
        )

    logger.info("comps triggered property_id={} arv={}", property_id, result.get("arv"))
    return {"property_id": property_id, **result, "comp_count": len(comps)}


def _process_csv(csv_text: str, min_score: int, create_leads: bool, source_label: str | None = None) -> dict:
    from backend.scout.parser import parse_csv
    from backend.scout.scorer import calculate_distress_score
    from backend.lib.db import insert_lead, get_lead_by_property

    from backend.scout.cron import merge_stored_rows, save_source
    properties = merge_stored_rows(parse_csv(io.StringIO(csv_text)), source_label)
    logger.info("csv_upload parsed={}", len(properties))

    upserted = 0
    scored = 0
    leads_created = 0
    skipped_score = 0
    errors = 0

    for prop in properties:
        try:
            score = calculate_distress_score(prop)
            prop["distress_score"] = score

            upsert_property(prop)
            upserted += 1
            if prop.get("id"):
                save_source(prop, prop["id"])

            if score < min_score:
                skipped_score += 1
                continue

            scored += 1

            if create_leads and prop.get("id"):
                existing = get_lead_by_property(prop["id"])
                if not existing:
                    csv_phone = prop.pop("_owner_phone", None)
                    csv_phone_2 = prop.pop("_owner_phone_2", None)
                    csv_email = prop.pop("_owner_email", None)
                    lead_id = insert_lead(prop["id"])
                    leads_created += 1
                    if csv_phone or csv_email:
                        try:
                            from backend.lib.db import _get_client
                            from datetime import datetime, timezone
                            lead_upd = {"updated_at": datetime.now(timezone.utc).isoformat()}
                            if csv_phone:
                                lead_upd["owner_phone"] = csv_phone
                                lead_upd["callable"] = True
                            if csv_email:
                                lead_upd["owner_email"] = csv_email
                            _get_client().table("leads").update(lead_upd).eq("id", lead_id).execute()
                            logger.info("csv_phone_stored lead_id={}", lead_id)
                        except Exception as ph_err:
                            logger.warning("csv_phone_store failed error={}", str(ph_err))
                else:
                    prop.pop("_owner_phone", None)
                    prop.pop("_owner_phone_2", None)
                    prop.pop("_owner_email", None)

        except Exception as e:
            logger.warning("csv_upload row_error error={}", str(e))
            errors += 1

    return {
        "parsed": len(properties),
        "upserted": upserted,
        "scored": scored,
        "leads_created": leads_created,
        "skipped_score": skipped_score,
        "errors": errors,
    }


@router.post("/properties/upload")
async def upload_properties_csv(
    file: UploadFile = File(...),
    min_score: int = Query(default=0),
    create_leads: bool = Query(default=True),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="File must be a .csv")

    contents = await file.read()
    if len(contents) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large (max 10MB)")

    try:
        csv_text = contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        csv_text = contents.decode("latin-1")

    from backend.scout.cron import source_label_for
    result = await run_in_threadpool(_process_csv, csv_text, min_score, create_leads, source_label_for(file.filename))
    logger.info("csv_upload complete result={}", result)
    return {"success": True, **result}


@router.get("/operations/rentcast/usage")
async def rentcast_usage_endpoint():
    from backend.comps import rentcast
    from backend.lib.db import rentcast_usage
    try:
        usage = await run_in_threadpool(rentcast_usage)
    except Exception as error:
        raise HTTPException(503, "RentCast usage unavailable") from error
    return {**usage, "enabled": rentcast.enabled(), "configured_cap": rentcast.monthly_cap()}


@router.post("/operations/rentcast/price")
async def rentcast_price_endpoint(body: dict):
    from backend.comps import rentcast
    limit = body.get("limit")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= rentcast.MAX_BATCH:
        raise HTTPException(422, "limit must be an integer from 1 to 50")
    try:
        return await run_in_threadpool(rentcast.price_batch, limit)
    except rentcast.RentcastDisabled as error:
        raise HTTPException(409, "RentCast is disabled") from error


@router.get("/operations/realtyapi/usage")
async def realtyapi_usage_endpoint():
    from backend.comps import realtyapi
    from backend.lib.db import realtyapi_usage
    try:
        usage = await run_in_threadpool(realtyapi_usage)
    except Exception as error:
        raise HTTPException(503, "RealtyAPI usage unavailable") from error
    return {**usage, "enabled": realtyapi.enabled(), "configured_cap": realtyapi.monthly_cap(), "daily_limit": realtyapi.daily_limit()}


@router.post("/operations/realtyapi/price")
async def realtyapi_price_endpoint(body: dict):
    from backend.comps import realtyapi
    limit = body.get("limit")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= realtyapi.MAX_BATCH:
        raise HTTPException(422, "limit must be an integer from 1 to 100")
    try:
        return await run_in_threadpool(realtyapi.price_batch, limit)
    except realtyapi.RealtyapiDisabled as error:
        raise HTTPException(409, "RealtyAPI is disabled") from error


@router.get("/operations/mail-list")
async def mail_list_endpoint(priced_only: bool = True):
    from backend.lib.db import mail_list
    try:
        rows = await run_in_threadpool(mail_list, priced_only)
    except Exception as error:
        raise HTTPException(503, "Mail list unavailable") from error
    return {"schema_version": 1, "priced_only": priced_only, "count": len(rows), "rows": rows}


@router.post("/operations/import-csv")
async def import_csv_endpoint(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="File must be a .csv")
    contents = await file.read()
    if not contents or len(contents) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File must be between 1 byte and 10MB")
    try:
        csv_text = contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        csv_text = contents.decode("latin-1")
    result = await run_in_threadpool(_process_csv, csv_text, 0, True)
    logger.info("csv_import complete result={}", result)
    return {"schema_version": 1, **result}
