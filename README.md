# 03-python-ebs-orphan-cost-report
AWS EBS Volume Audit and Cost Optimization
A lightweight Python automation tool that discovers old, unattached Amazon EBS volumes across AWS Organization accounts and enabled regions. It generates a CSV cost report and an optional deletion review plan to help identify unused storage and potential cost savings.
Problem Statement
Unattached EBS volumes continue to incur storage charges even when they are not connected to EC2 instances. In a multi-account AWS environment, manually identifying these volumes across regions is time-consuming. This tool automates discovery and reporting while keeping resource cleanup subject to manual review.
Features
- Discover active AWS accounts using AWS Organizations.
- Authenticate across accounts using AWS STS AssumeRole and temporary credentials.
- Scan enabled regions and handle paginated EBS inventory responses.
- Identify currently unattached volumes that are at least a configurable number of days old.
- Estimate monthly storage costs and potential savings.
- Protect volumes tagged keep=true from the deletion plan while including them in the cost report.
- Generate a CSV cost report and an optional CSV deletion plan.
- Handle AWS API failures at account and region level, with configured retries for STS and EC2.
- Return a nonzero exit code when the scan fails or is incomplete.
- Perform read-only AWS operations; no volumes are deleted.
