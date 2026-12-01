"""Audit old unattached EBS volumes across AWS Organizations."""



import argparse
import csv
import logging
from datetime import datetime, timezone

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError, BotoCoreError

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

CONFIG = Config(retries={"mode": "standard", "max_attempts": 5})
FIELDS = [
    "account_id", "account_name", "region", "volume_id",
    "volume_type", "size_gib", "age_days",
    "monthly_cost_usd", "delete_candidate"
]


def get_accounts(session):
    """Discover active AWS accounts."""
    org = session.client("organizations", region_name="us-east-1", config=CONFIG)
    accounts = []
    for page in org.get_paginator("list_accounts").paginate():
        for account in page["Accounts"]:
            if account["State"] == "ACTIVE":
                accounts.append(account)
    return accounts


def assume_role(sts, account_id, role_name):
    """Authenticate to a member account using temporary credentials."""
    creds = sts.assume_role(
        RoleArn=f"arn:aws:iam::{account_id}:role/{role_name}",
        RoleSessionName="EBSAudit"
    )["Credentials"]

    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"]
    )


def scan_region(session, account, region, days, price):
    """Find old unattached EBS volumes in one region."""
    ec2 = session.client("ec2", region_name=region, config=CONFIG)
    rows = []
    now = datetime.now(timezone.utc)

    pages = ec2.get_paginator("describe_volumes").paginate(
        Filters=[{"Name": "status", "Values": ["available"]}]
    )

    for page in pages:
        for vol in page["Volumes"]:
            age = (now - vol["CreateTime"]).days
            if age < days or vol.get("Attachments"):
                continue

            tags = {t["Key"]: t["Value"] for t in vol.get("Tags", [])}
            protected = tags.get("keep", "").lower() == "true"

            rows.append({
                "account_id": account["Id"],
                "account_name": account["Name"],
                "region": region,
                "volume_id": vol["VolumeId"],
                "volume_type": vol["VolumeType"],
                "size_gib": vol["Size"],
                "age_days": age,
                "monthly_cost_usd": round(vol["Size"] * price, 2),
                "delete_candidate": "no" if protected else "yes"
            })

    return rows


def scan_all(session, role_name, days, price):
    """Scan all active accounts and enabled regions."""
    sts = session.client("sts", region_name="us-east-1", config=CONFIG)
    current_account = sts.get_caller_identity()["Account"]
    rows, errors = [], []

    for account in get_accounts(session):
        account_id = account["Id"]
        log.info("Scanning account: %s", account["Name"])

        try:
            if account_id == current_account:
                member = session
            else:
                member = assume_role(sts, account_id, role_name)

            ec2 = member.client("ec2", region_name="us-east-1", config=CONFIG)
            regions = ec2.describe_regions()["Regions"]
        except (ClientError, BotoCoreError) as err:
            errors.append(f"{account_id}: {err}")
            continue

        for region in regions:
            name = region["RegionName"]
            try:
                rows.extend(scan_region(member, account, name, days, price))
            except (ClientError, BotoCoreError) as err:
                errors.append(f"{account_id}/{name}: {err}")

    return rows, errors


def write_csv(filename, rows):
    """Write results to a CSV file."""
    with open(filename, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--role-name", default="EbsAuditRole")
    parser.add_argument("--price", type=float, default=0.08)
    parser.add_argument("--profile")
    parser.add_argument("--deletion-plan", action="store_true")
    args = parser.parse_args()

    if args.days < 1 or not 0 <= args.price < float("inf"):
        parser.error("Days must be positive and price must be finite and non-negative")

    try:
        session = boto3.Session(profile_name=args.profile)
        rows, errors = scan_all(session, args.role_name, args.days, args.price)

        write_csv("cost_report.csv", rows)
        candidates = [row for row in rows if row["delete_candidate"] == "yes"]

        if args.deletion_plan:
            write_csv("deletion_plan.csv", candidates)
            log.info("Deletion plan created. No volumes deleted.")

        total_cost = sum(r["monthly_cost_usd"] for r in rows)
        savings = sum(r["monthly_cost_usd"] for r in candidates)

        print("\n----- Audit Summary -----")
        print(f"Unattached volumes: {len(rows)}")
        print(f"Deletion candidates: {len(candidates)}")
        print(f"Estimated monthly cost: ${total_cost:.2f}")
        print(f"Potential monthly savings: ${savings:.2f}")
        print(f"Scan errors: {len(errors)}")

        for error in errors:
            log.error(error)

        if errors:
            log.warning("Scan incomplete. Review errors before using reports.")
            return 1

        return 0
    except (ClientError, BotoCoreError, OSError) as err:
        log.error("Audit failed: %s", err)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
