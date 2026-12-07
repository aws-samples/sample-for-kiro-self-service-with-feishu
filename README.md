# Self-service Kiro credit pool accounts with Feishu

English | [中文](README.zh-CN.md)

This sample shows how to run a self-service portal for [Kiro](https://kiro.dev) accounts that use a
**credit pool** (shown as *Credit sharing* in the Kiro console). Employees sign in with Feishu, request
an account or a higher monthly usage limit, and administrators approve the request on an interactive
Feishu card. After approval, the backend provisions everything on AWS:

1. creates the user in **AWS IAM Identity Center** and adds it to a group,
2. sends the password setup email,
3. adds the user to the Kiro credit pool and assigns a seat,
4. optionally sets a per-user monthly usage limit,
5. records the Feishu-user-to-Identity-Center-user mapping in **Amazon DynamoDB**.

Administrators also get a web console for the credit pool (remaining credits, seats, burn rate and
forecast), per-user usage from the **Kiro User Activity Report** (Amazon S3 + Amazon Athena), and
account governance (deactivate, reactivate, recycle, import existing users), with an audit trail.

> Kiro accounts whose profile was created after November 2026 can only manage users through the credit
> pool. Every seat costs USD 20 per month and contributes 500 credits to a shared pool; there is no
> overage. See the Kiro documentation for current pricing.

## Architecture

![Architecture](docs/architecture-aws.png)

| Component | AWS service / technology | Purpose |
|---|---|---|
| Web app (FastAPI + React) | Amazon EC2 (private, no inbound ports) | Self-service UI, admin console, REST API |
| Identity | AWS IAM Identity Center | Kiro users and groups; password setup email |
| Kiro credit pool | Kiro management APIs (SigV4) | Pool membership, seats, usage limits, purchase history |
| State | Amazon DynamoDB | Account mapping table and request / audit table |
| Usage analytics (optional) | Amazon S3, AWS Glue Data Catalog, Amazon Athena | Per-user monthly credits from the Kiro User Activity Report |
| Configuration | AWS Systems Manager Parameter Store (SecureString) | `.env` for the service, fetched at start-up |
| Quotas | Service Quotas | Read Kiro quotas shown in the admin console |
| Chat approval | Feishu open platform (OAuth + WebSocket long connection) | Sign-in, approval cards; no public callback endpoint required |

Design choices:

- **No long-term AWS keys.** The service uses the IAM role of the EC2 instance only. The repository ships a
  scoped-down policy with explicit actions ([`infra/iam-policy-least-privilege.json`](infra/iam-policy-least-privilege.json)):
  Identity Store actions are limited to your identity store, group membership to the Kiro group, and
  Identity Center application assignments to the Kiro profile and credit pool applications. A few actions still need `Resource: "*"`
  because they have no resource-level permissions or are not yet in the Service Authorization Reference
  (see [Important notes](#important-notes)). Review it against your own requirements before use.
- **No public ingress.** Feishu card callbacks arrive over an outbound WebSocket connection. The web app
  listens on `127.0.0.1:8000`; for testing, use an SSM Session Manager port forward.
- **Identity Center `UserId` as the anchor.** The mapping table is keyed by the immutable `UserId`, so
  renames do not break the mapping. One Feishu user can own one Kiro account.
- **Live state first.** Pool membership and effective limits are read from AWS on every view, so changes
  made directly in the Kiro console are reflected; the mapping table is a fallback snapshot.
- **Idempotent provisioning.** Approvals are claimed with DynamoDB conditional updates. Failed or
  interrupted requests can be retried, and an existing Identity Center user is only adopted when its
  email matches the request.

## Screenshots

The UI is in Simplified Chinese because it targets Feishu users. Screenshots use synthetic data from
[`backend/demo_server.py`](backend/demo_server.py).

| My account | Apply for an account | Request a higher limit |
|---|---|---|
| ![My account](docs/screenshots/02-user-dashboard.png) | ![Apply](docs/screenshots/03-apply-modal.png) | ![Limit change](docs/screenshots/04-limit-change-modal.png) |

| Credit pool overview | Accounts |
|---|---|
| ![Credit pool](docs/screenshots/06-admin-pool.png) | ![Accounts](docs/screenshots/07-admin-accounts.png) |

## Prerequisites

- An AWS account with Kiro enabled on a credit pool (postpaid or prepaid) and AWS IAM Identity Center.
- A Feishu custom app (bot capability, long-connection event subscription, OAuth redirect URL).
- Python 3.10+ (3.12 recommended) and Node.js 20+.
- An IAM role for the runtime with [`infra/iam-policy-least-privilege.json`](infra/iam-policy-least-privilege.json)
  (replace `ACCOUNT_ID`, `REGION`, `IDENTITY_STORE_ID`, `SSO_INSTANCE_ID`, `KIRO_PROFILE_APPLICATION_ID`, `KIRO_POOL_APPLICATION_ID` and `KIRO_GROUP_ID`).
- **Which account the role runs in.** The role must run in the AWS account that holds the Kiro profile
  and can manage the IAM Identity Center directory. This sample was tested with an account instance of
  IAM Identity Center, where both are in one account. With an organization instance, prefer the
  [delegated administrator account](https://docs.aws.amazon.com/singlesignon/latest/userguide/delegated-admin.html)
  over the management account. Treat the role as highly privileged: anyone who can use it can create and
  delete users in your Identity Center directory and add them to the Kiro group. Restrict who can assume
  it, who can sign in to the instance, and who is listed in `ADMIN_OPEN_IDS`.

## Deploy

The step-by-step guide, including Feishu app permissions, environment variables and an end-to-end
verification checklist, is in [docs/DEPLOY-AND-VERIFY.md](docs/DEPLOY-AND-VERIFY.md) (Chinese). In short:

```bash
# 1. DynamoDB tables
python infra/create_table.py

# 2. Store the service configuration as an SSM SecureString (never in user data)
cp backend/.env.example .env   # fill in resource identifiers only; no AWS keys
aws ssm put-parameter --name /kiro-pool-bot/env --type SecureString --value file://.env

# 3. Launch Amazon Linux 2023 on EC2 with the instance role, IMDSv2 required, encrypted EBS,
#    no inbound security group rules, and infra/ec2/user-data.sh as user data.

# 4. Test through SSM port forwarding, then open http://localhost:8000
aws ssm start-session --target <instance-id> --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8000"],"localPortNumber":["8000"]}'
```

This sample covers a test deployment only: the console is reached through SSM port forwarding. Giving
employees browser access needs an HTTPS entry point and authentication designed and reviewed by your own
security team; it is out of scope for this sample (see section 3.4 of the deployment guide).

## Local development

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests/ -q          # uses moto and mocks; no AWS access needed

# Demo server with synthetic data (no AWS calls, listens on 127.0.0.1:8801 only)
cd ../frontend && npm ci && npm run build && cd ../backend
ADMIN_OPEN_IDS=ou_demo_admin python demo_server.py
```

## Important notes

- **Permissions without resource scoping.** `sso:ListInstances`, `sso-directory:UpdatePassword` and
  `sts:GetCallerIdentity` do not support resource-level permissions, and the Kiro credit pool actions
  (`q:*`, `user-subscriptions:*` in the policy) are not yet in the Service Authorization Reference, so
  they use `Resource: "*"`. IAM Access Analyzer reports `INVALID_ACTION` for seven of the Kiro actions.
- **Fail-closed defaults.** With `ALLOWED_GROUPS` empty, employees can only request the default group
  (`KIRO_GROUP_NAME`). `REQUIRE_FEISHU_EMAIL_MATCH` defaults to `true`, so the requested email must match
  the Feishu sign-in email. Recycling an account only works for accounts in the portal's mapping table.
- **Kiro credit pool APIs.** The credit pool management operations are not yet available in the AWS SDKs.
  This sample calls the same SigV4-signed endpoints that the Kiro console uses
  (`management.{region}.kiro.dev`, `service.user-subscriptions.{region}.amazonaws.com`), and the
  IAM Identity Center operation that sends the password setup email. They may change without notice;
  all calls are isolated in [`backend/app/kiro_api.py`](backend/app/kiro_api.py).
- **Costs.** Each user added to a postpaid pool is billed per seat (prorated in the first month). EC2,
  DynamoDB on-demand, S3 and Athena are billed separately. Remove users you no longer need from the pool.
- **Cleanup.** Recycle test users from the admin console, then terminate the EC2 instance and delete the
  DynamoDB tables, the SSM parameter, the IAM role and, if created, the report bucket and Athena table.

## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

This is sample code, for non-production usage. You should work with your security and legal teams to
meet your organizational security, regulatory and compliance requirements before deployment.

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.
