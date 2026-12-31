"""Generate the synthetic incident dataset. No real logs, people or systems are used.

Each row is rendered from a hand-written template. The template id is kept so the
train/test split can hold out whole templates, not just rows (see ml/dataset.py).
"""
import csv
import random
from pathlib import Path

from extra_training_templates import EXTRA

TEMPLATES = {
    "schema_change": [
        "{pipe} failed: column {col} not found in source table {table}",
        "Load job for {table} rejected, field {col} changed type from INTEGER to STRING",
        "{pipe} aborted because the incoming file has {n} columns but the target expects fewer",
        "Unrecognized name {col} while running the {table} transformation",
        "Avro reader schema is incompatible with writer schema for topic {topic}",
        "Source team renamed {col} in {table} and the merge step no longer compiles",
        "Provided schema does not match table {table}. Field {col} is missing in new schema",
        "dbt model {table} broke after a new nested field was added upstream",
        "Cannot parse message on {topic}: unknown field {col}",
        "Contract check failed for {table}: mode of {col} moved from NULLABLE to REQUIRED",
        "{pipe} error, header row of the CSV export has a different column order today",
        "Protobuf decode error on {topic} after producer released a new message definition",
        "View {table} is invalid because it references a dropped column {col}",
        "Struct type mismatch when writing {table}, expected {col} as TIMESTAMP and got DATE",
        "Data type of {col} was altered in the ERP extract, casting fails in {pipe}",
        "Partition column definition of {table} was modified so append is refused",
        "JSON payload structure changed, key {col} is now an array",
        "{pipe} stopped: additional columns detected in {table} and schema evolution is disabled",
        "Table {table} was recreated with a new layout and the insert statement has wrong arity",
        "Registry rejected version {n} of the {topic} schema as not backward compatible",
    ],
    "data_quality": [
        "{pipe} quality check failed: {n} null values in {col}",
        "Duplicate primary keys found in {table}, {n} rows affected",
        "Row count of {table} dropped by {n} percent compared with yesterday",
        "Negative quantities detected in {col} for {n} records",
        "Assertion failed on {table}: {col} has values outside the accepted range",
        "Freshness is fine but totals in {table} do not reconcile with the finance ledger",
        "{n} orphan records in {table} have no matching style code",
        "Unexpected values in {col}: found UNKNOWN and N/A",
        "Uniqueness test on {col} failed with {n} repeated entries",
        "Anomaly detected, average of {col} is {n} times higher than the weekly mean",
        "Defect rate above 100 percent reported in {table}, figures are clearly wrong",
        "Referential integrity test failed between {table} and the plant master",
        "{pipe} loaded blank strings into {col} for {n} rows",
        "Dates in the future found in {col} of {table}",
        "Dashboard shows doubled output because {table} contains repeated batches",
        "Validation rule for {col} broken: {n} entries have invalid format",
        "Outliers in {col} exceed threshold in the {table} expectation suite",
        "Currency codes are mixed within {col}, sums in {table} are inaccurate",
        "{n} percent of {col} is empty after the {pipe} run",
        "Checksum of {table} differs from the source, some records look corrupted",
    ],
    "access_permission": [
        "{pipe} failed with 403: service account lacks bigquery.tables.getData on {table}",
        "Permission denied while reading gs bucket for {pipe}",
        "Access Denied: user does not have permission to query table {table}",
        "Service account key used by {pipe} has expired",
        "401 Unauthorized returned by the ERP API, token rejected",
        "Role was revoked for the {pipe} identity after the quarterly access review",
        "Caller does not have storage.objects.create on the landing bucket",
        "Secret Manager refused to return the password for {pipe}",
        "VPC service perimeter blocks {pipe} from calling the warehouse",
        "Analysts report they are not authorized to open {table} since this morning",
        "Row level policy on {table} hides all records from the {pipe} account",
        "Authentication to the SFTP server failed, invalid credentials",
        "Pub/Sub subscriber on {topic} is missing the required IAM binding",
        "Login to the warehouse rejected because the account is disabled",
        "OAuth consent was withdrawn so {pipe} can no longer obtain a token",
        "KMS key access denied when decrypting {table}",
        "{pipe} cannot impersonate the loader identity, actAs is forbidden",
        "Column {col} is protected by a policy tag and the job has no reader grant",
        "SSL client certificate for {pipe} is no longer trusted and access is refused",
        "Firewall rule plus missing privilege stops {pipe} from logging in to the database",
    ],
    "resource_limit": [
        "{pipe} killed: container exceeded memory limit of {n} GB",
        "Quota exceeded: too many concurrent queries in the project",
        "Resources exceeded during query execution on {table}",
        "Dataflow job for {topic} cannot scale, CPU quota of {n} reached",
        "Java heap space OutOfMemoryError in {pipe}",
        "Disk full on worker while sorting {table}, no space left on device",
        "Slot capacity is saturated and {pipe} queries queue for {n} minutes",
        "Pod for {pipe} evicted because the node is under memory pressure",
        "Rate limit hit, API returned 429 after {n} calls",
        "{pipe} timed out after {n} minutes, the join on {table} is too large",
        "Executor lost, Spark stage ran out of memory during shuffle",
        "Autoscaler reached the maximum of {n} workers and backlog keeps growing",
        "Connection pool exhausted for the {table} database",
        "Daily load job limit reached for {table}",
        "Worker OOMKilled with exit code 137 in {pipe}",
        "Query on {table} scanned {n} TB and breached the bytes billed cap",
        "Zone has insufficient capacity to start the cluster for {pipe}",
        "Temporary storage usage at {n} percent, shuffle writes are failing",
        "CPU throttling makes {pipe} run {n} times longer than normal",
        "Ingestion quota per minute exhausted on {topic}",
    ],
    "upstream_delay": [
        "{pipe} is waiting: source file for {table} has not arrived",
        "ERP nightly export is {n} minutes late",
        "Sensor timed out waiting for the partition of {table}",
        "No new messages on {topic} for {n} minutes",
        "Vendor feed for {table} was not delivered before the cut-off",
        "Dependency {pipe} has not finished so the downstream run is on hold",
        "Plant gateway is offline and shift data has not been received",
        "Yesterday's partition of {table} is still empty, extract has not started",
        "{table} is stale, last update was {n} hours ago",
        "SFTP drop folder is empty at the scheduled time for {pipe}",
        "Upstream maintenance window overran, {pipe} start is postponed",
        "Late arrival of the {topic} batch, SLA missed by {n} minutes",
        "Source system is still closing the month and the extract is pending",
        "API of the logistics partner is down, {table} cannot be refreshed yet",
        "The {pipe} trigger file did not show up",
        "Data for the night shift is delayed, gateway sync is behind by {n} minutes",
        "Replication lag from the ERP database is {n} minutes",
        "Waiting on the finance system to publish {table}",
        "Freshness alert: {table} has not been updated since the previous day",
        "Producer for {topic} stopped sending events and consumers are idle",
    ],
}
SLOTS = {
    "pipe": ["fabric_inventory_daily", "sewing_output_hourly", "order_sync", "cutting_plan_load",
             "quality_inspection_etl", "shipment_tracker", "payroll_hours_feed", "dye_lot_import"],
    "table": ["fct_line_output", "dim_style", "stg_purchase_orders", "fct_defects",
              "stg_shipments", "dim_plant", "fct_fabric_usage", "stg_attendance"],
    "col": ["style_code", "order_qty", "defect_count", "shift_id", "line_no", "lot_number", "ship_date"],
    "topic": ["machine-events", "order-updates", "quality-scans", "gateway-telemetry"],
}
CONTEXT = [
    "", "", "Retry 2 of 3 failed.", "The production dashboard is affected.", "Morning report is blocked.",
    "Please check before the 08:00 planning meeting.", "This also happened last week.", "Run is marked failed in Airflow.",
]
VARIANTS = 4


def main():
    rng = random.Random(5804)
    rows = []
    # The original templates are rendered first, so the frozen test rows never change.
    for prefix, source in (("", TEMPLATES), ("extra-", EXTRA)):
        for label, templates in source.items():
            for index, template in enumerate(templates):
                for _ in range(VARIANTS):
                    text = template.format(n=rng.randint(3, 95), **{k: rng.choice(v) for k, v in SLOTS.items()})
                    rows.append((f"{prefix}{label}-{index:02d}", f"{text}. {rng.choice(CONTEXT)}".strip(), label))
    path = Path(__file__).with_name("incidents.csv")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["template_id", "text", "label"])
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {path}")


if __name__ == "__main__":
    main()
