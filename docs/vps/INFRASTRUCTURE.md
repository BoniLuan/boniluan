# Shared machine infrastructure

Reference for people and coding agents creating or maintaining projects under `/home/luan/projects`.
Read this before choosing ports, Docker names, storage, domains, or deployment commands.

Last inspected: **2026-10-23**. This document combines repository configuration, runtime inspection and the security maintenance recorded at the end of this file. Runtime observations are a snapshot; recheck before deployment. Proposed conventions below apply to new work and do not imply existing projects have been changed.

## Machine and deployment model

- Workspace: `/home/luan/projects`, containing eight project directories, each described below.
- Host: Ubuntu 26.04 LTS, x86_64, 4 logical CPUs, about 7.8 GiB RAM, no swap.
- Root filesystem: about 96 GiB total; current usage is recorded in the 2026-10-23 maintenance report. Recovery images and build caches are retained.
- Docker Engine 29.9.2 and Docker Compose v5.6.1; deployments use the `docker compose` command.
- Seven active Compose stacks, 27 running containers. Vigil's development PostgreSQL container is stopped; two old `hello-world` containers are also stopped.
- Docker/containerd run as host services. SSH is running; TCP 2277 is listening on all interfaces (process ownership was not available from the listener inspection). Reserve it for host administration.
- Host DNS uses local port 53; chrony uses loopback UDP 323. Remote editor processes also use changing high loopback ports.
- Application hosting uses Docker Nginx in `boniluan`, with Certbot. No separate host Nginx service appeared in the running service inventory.
- The 2026-10-23 maintenance verified current public routes, UFW/SSH, Docker port publications, backups and simulated certificate renewal. DNS-provider account settings were not changed. Nginx contains Cloudflare trusted-proxy ranges; this alone does not verify current DNS proxying.

## Project inventory

| Directory | Purpose and implementation | Deployment and observed state |
| --- | --- | --- |
| `boniluan/` | Personal portfolio: static HTML/CSS/assets on Nginx 1.30.6 Alpine. Also owns the shared HTTP/HTTPS edge and certificate renewal. | `compose.yaml`, project `boniluan`: `web` (`boniluan-home`) and `certbot` (`boniluan-certbot`) running. Web healthy. |
| `finpulse/` | Brazilian economic data, financial calculations, alerts, and AI explanations. PHP 8.5.12/Slim API, Python 3.12/FastAPI AI worker, static frontend, Nginx gateway, PostgreSQL 16, Redis 7, Mailpit. | `docker-compose.yml`, project `finpulse`: nine running services: `gateway`, `api`, `web`, `ai-worker`, `collector`, `scheduler`, `db`, `redis`, `mailpit`. |
| `sitio/` | Event planning site with attendance, voting, market organization, and admin UI. Node.js 24 native HTTP APIs and SQLite. | `compose.yaml`, project `sitio`: `app` (`sitio-role`) running and healthy. |
| `vigil/` | HTTP monitoring platform: Go API/UI, background worker, PostgreSQL 17; separate Prometheus/Grafana/exporter stack. | Production: `deploy/vigil/compose.yaml`, project `vigil`, three running services. Monitoring: `deploy/observability/compose.yaml`, project `vigil-observability`, four running services. Root `compose.yaml` is a separate development database, project `vigil-dev`, currently stopped. |
| `platform-lab/` | Shared Kubernetes learning infrastructure, cluster lifecycle and documentation. | Kind cluster `portfolio-lab` configured but not created; no application deployed automatically. See [platform guide](platform-lab/README.md). |
| `relay/` | Go/PostgreSQL webhook delivery service with authenticated ingestion, signed delivery, history, quotas, retention and monitoring. | Personal public deployment on `relay.boniluan.com`, retaining project `relay-dev` and its dedicated DB volume. API/worker/exporter and signed demo receiver are active. Alertmanager remains stopped; notification routing was not activated by this maintenance. See [Relay deployment](relay/docs/DEPLOYMENT.md). |
| `lume/` | API-first personal finance platform. Python 3.14/FastAPI, React/TypeScript/Vite gateway, and MariaDB 11.4 LTS. | Public production deployment on `lume.boniluan.com`, project `lume`: database, API, and gateway healthy. Shared Prometheus integration is active. |
| `cv/` | LaTeX CV source (`main.tex`), PDF (`Luan-Bonifacio-CV.pdf`), and build log. | No service or deployment configuration found. No network port or container allocated. |

Project-specific references: [Boniluan instructions](boniluan/AGENTS.md), [FinPulse workflow](finpulse/docs/WORKFLOW.md), [FinPulse architecture](finpulse/docs/architecture.md), [Sítio README](sitio/README.md), [Vigil deployment](vigil/docs/DEPLOYMENT.md), [Vigil architecture](vigil/docs/ARCHITECTURE.md), and [Lume deployment](lume/docs/DEPLOYMENT.md).

## Traffic and domain ownership

```text
Incoming HTTP :80 / HTTPS :443
  -> boniluan-home (Nginx :8080 / :8443)
       -> boniluan.com, www.boniluan.com: static portfolio
       -> finpulse.boniluan.com: finpulse-gateway:80
            -> private FinPulse frontend / PHP API / supporting services
       -> sitio.boniluan.com: sitio-role:3000
       -> vigil.boniluan.com: vigil-api:8080
       -> relay.boniluan.com: static site plus relay-public-api:8080
            -> signed demo receiver: relay-demo-receiver:8080
       -> lume.boniluan.com: lume-gateway:8080
            -> private lume-api:8000 -> private MariaDB:3306

All proxy-to-application connections above use Docker network web-proxy.
Grafana also runs at host loopback :3000 and is routed at grafana.boniluan.com. Its own authentication is required for private APIs.
```

| Domain | Owner / target | Observed routing |
| --- | --- | --- |
| `boniluan.com`, `www.boniluan.com` | Boniluan static site | Active Nginx HTTPS server. |
| `finpulse.boniluan.com` | `finpulse-gateway:80` | Active Nginx HTTPS proxy. |
| `sitio.boniluan.com` | `sitio-role:3000` | Active Nginx HTTPS proxy. |
| `vigil.boniluan.com` | `vigil-api:8080` | Active Nginx HTTPS proxy. `/` and `/assets/` public; other routes use Basic Auth; exact `/metrics` returns 404. |
| `relay.boniluan.com` | Relay site, authenticated API and signed demo receiver | Active dedicated TLS route. Only `/api/v1/` and exact `/demo/hook` proxy to Relay; metrics and readiness remain private. |
| `lume.boniluan.com` | `lume-gateway:8080` | Active HTTPS application and `/api/v1` route. Metrics, readiness, and gateway health endpoints remain private. |
| `grafana.boniluan.com` | Grafana, `grafana:3000` | Active HTTPS route; private API requests without credentials return 401. |
| `status.boniluan.com` | Vigil public status | Active public status route to Vigil. |

The edge uses `/etc/letsencrypt/live/boniluan.com/{fullchain.pem,privkey.pem}` for its HTTPS servers. Certbot renews every 12 hours using the shared ACME webroot; Nginx reloads every 6 hours. Existing certificates and Vigil's htpasswd file are startup dependencies. Adding a hostname requires coordinated DNS, certificate coverage, and Nginx changes. Preserve existing certificate names when expanding the shared certificate.

**Active configuration versus optional override:** the current `boniluan` stack was launched with only `boniluan/compose.yaml`. Its image copies `boniluan/nginx/default.conf`, `vigil.conf`, `relay.conf`, and `lume.conf`; no Nginx configuration bind mount was observed. Editing these source files therefore requires rebuilding/recreating the web container before a reload can apply them. `vigil/deploy/nginx/edge.override.yaml` instead mounts `vigil/deploy/nginx/vigil.conf`, which includes Grafana. That override is not currently active. Choose and document the intended source before changing routing; do not assume both copies are in use.

## Port registry and existing conflicts

A container listening internally on a port does **not** reserve that host port. Internal ports may repeat across isolated containers; published host ports may not overlap on the same address.

| Host binding | Owner | Status / implications |
| --- | --- | --- |
| All interfaces TCP `80`, `443` (IPv4/IPv6) | `boniluan-home` | In use. Sole shared web edge; new applications must route through it. Maps to container `8080`, `8443`. |
| All interfaces TCP `2277` (IPv4/IPv6) | Host administration reservation | Listening; do not allocate to projects. |
| `127.0.0.1:8080` | Vigil production API | In use. `VIGIL_API_PORT`, default 8080. Conflicts with FinPulse development gateway default. |
| `127.0.0.1:3000` | Vigil Grafana | In use. `GRAFANA_PORT`, default 3000. Conflicts with Sítio's native `npm start` default. Sítio's container does not publish a host port. |
| `127.0.0.1:18081` | Relay Compose/native API | Active personal API loopback binding; native and Compose cannot run on this port simultaneously. |
| `127.0.0.1:18082` | Relay native metrics exporter | Reserved, opt-in; Compose exporter publishes no host port. See 2026-09-15 allocation below. |
| `127.0.0.1:15173` | Lume development Vite client | Reserved by `lume-dev`; not currently listening. |
| `127.0.0.1:18100` | Lume development API | Reserved by `lume-dev`; not currently listening. |
| `127.0.0.1:18080` | Relay Kubernetes port-forward | Reserved for interactive lab access; no permanent listener. |
| `127.0.0.1:16443` | Shared platform kind Kubernetes API | Reserved for `portfolio-lab`; cluster not created. |
| `127.0.0.1:5432` | Vigil development DB / FinPulse development DB | Not listening at inspection. Both configurations claim it; cannot start both unchanged. The stopped Vigil development container retains this mapping. |
| `127.0.0.1:8000` | FinPulse development AI worker | Configured only in development override; not currently published. |
| `127.0.0.1:8081` | FinPulse development frontend | Configured only in development override; not currently published. |
| `127.0.0.1:6379` | FinPulse development Redis | Configured only in development override; not currently published. |
| `127.0.0.1:8025`, `127.0.0.1:1025` | FinPulse development Mailpit UI / SMTP | Configured only in development override; not currently published. |

Internal-only endpoints include FinPulse PHP-FPM `9000`, AI worker `8000`, PostgreSQL `5432`, Redis `6379`, Mailpit `1025`/`8025`; Sítio `3000`; Vigil PostgreSQL `5432`, worker operations `9090`, Prometheus `9090`, Node Exporter `9100`, and cAdvisor `8080`; Lume gateway `8080`, API `8000`, and MariaDB `3306`. Do not publish them just to make container-to-container connections.

For new development bindings, choose an unused loopback port after checking both this registry and `ss`. Record the actual allocation here. No unlisted port is guaranteed free. To run Sítio natively, select a free `PORT` rather than its default 3000. Resolve FinPulse's 8080 and database conflicts using an explicit development configuration before starting it.

## Docker networks and names

| Network | Current users / purpose | Integration rule |
| --- | --- | --- |
| `web-proxy` | Edge, FinPulse gateway, Sítio app, Vigil API, Grafana, Relay API/demo receiver, Lume gateway | Shared external bridge. Attach only services that need edge access; use unique project-prefixed upstream aliases for new services. |
| `boniluan_default` | Edge and Certbot | Boniluan-owned network. |
| `finpulse_default` | All nine FinPulse services | Project backend bridge, not marked `internal: true`; only gateway also joins `web-proxy`. |
| `vigil_app` | Vigil PostgreSQL, API, worker | Private network marked `internal: true`; do not attach unrelated applications. |
| `vigil-monitoring` | Vigil API/worker, Prometheus, Grafana, Relay metrics, Lume API | Shared external monitoring bridge. New metrics integration requires an explicit scrape target and unique alias. |
| `vigil-host-metrics` | Prometheus, Node Exporter and cAdvisor only | Internal bridge; application services must not join it. |
| `vigil-dev_default` | Stopped Vigil development database | Development-owned network. |
| `lume_backend` | Lume MariaDB and API | Production-private internal bridge; do not attach unrelated services. |
| `lume_frontend` | Lume API and gateway | Production-private internal bridge between the gateway and API. |
| `finpulse-dev-web-proxy` | Declared by FinPulse development override | Not present at inspection. Managed development network, not the production edge. |

Existing edge names to preserve: `boniluan-home`, `boniluan-certbot`, `finpulse-gateway`, `sitio-role`, `vigil-api`, `grafana`, `relay-public-api`, `relay-demo-receiver`, and `lume-gateway`. Monitoring names include `vigil-worker`, `prometheus`, `node-exporter`, `cadvisor`, `relay-metrics`, and `lume-api-metrics`. Avoid generic new service aliases such as `app`, `api`, or `web` on a shared network; Compose service names also participate in Docker DNS.

Use a unique Compose project name and a separate name for development. **FinPulse's production and development commands both currently use project name `finpulse`.** Running `make dev-up` in the live checkout can reconfigure production containers, and `make dev-down` can remove them. A separate checkout alone is insufficient because the Compose file sets the name explicitly. Override the project name (for example with `-p finpulse-dev`), also isolate image tags, volumes, credentials and ports, and inspect the resulting configuration before using development tooling here.

## Persistent data and configuration ownership

| Resource | Owner / mount | Handling |
| --- | --- | --- |
| `boniluan_letsencrypt` | Edge read-only, Certbot read/write at `/etc/letsencrypt` | Shared certificates, keys, renewal state. Preserve and back up securely. |
| `boniluan_certbot-webroot` | Edge read-only, Certbot read/write at `/var/www/certbot` | ACME challenges; required for webroot renewal. |
| `finpulse_db-data` | FinPulse PostgreSQL `/var/lib/postgresql/data` | Financial/user/application data; use database-consistent backups. |
| `sitio_sitio-data` | Sítio `/app/data`, database `/app/data/sitio.db` | Attendance, votes, and organization data; use a SQLite-consistent backup or stop writes first. |
| `vigil-postgres-data` | Vigil production PostgreSQL | Monitor configuration and durable execution history; migrations are explicit, separate from API startup. |
| `vigil-prometheus-data` | Prometheus `/prometheus` | Metrics retention configured to 30 days. |
| `vigil-grafana-data` | Grafana `/var/lib/grafana` | Grafana state; provisioning and dashboards also bind-mounted from Vigil's repository. |
| `vigil-dev_vigil_postgres_data` | Vigil development database | Separate development data; stopped does not mean disposable. |
| `relay-dev_relay_pgdata` | Relay PostgreSQL 17.11 | Live personal events, destinations and delivery history; use coordinated dumps and preserve the keyring separately. |
| `lume_mariadb_data` | Lume MariaDB 11.4 `/var/lib/mysql` | Live personal finance and authentication data; use Lume's encrypted logical backup and isolated restore drill. |
| `finpulse/.env`, `sitio/.env` | Per-project configuration | Keep secrets out of Git and this reference. Use example files for variable names. |
| `/home/luan/.config/vigil/vigil.env`, `observability.env` | Documented Vigil production environment files | Pass explicitly using `--env-file`; secret contents were not inspected. |
| `/home/luan/.config/vigil/htpasswd` | Mounted into edge at `/etc/nginx/.htpasswd-vigil` | Shared edge startup dependency for Vigil authentication. Preserve ownership/readability. |
| `/home/luan/.config/lume` | Lume database/session secrets and backup identity | Directory 0700. Compose-mounted secret files are 0444 inside the private directory; backup private key is 0600. Never commit or print contents. |
| `/home/luan/backups/lume` | Encrypted MariaDB dumps and SHA-256 sidecars | Directory 0700, artifacts 0600. Copy encrypted artifacts and the identity backup to separate off-host storage. |

Additional volumes exist: `vigil_vigil_postgres_data`, `vigil-observability_grafana_data`, `vigil-observability_prometheus_data`, `vigil_go_build_cache`, `vigil_go_mod_cache`, and anonymous volumes. Running Redis uses an anonymous `/data` volume and Certbot an anonymous `/var/lib/letsencrypt` volume. Names resembling older deployments are not proof that data is obsolete; inspect all container references and establish ownership before cleanup.

Do not reuse another project's database credentials or volume. Avoid machine-wide prune commands and `docker compose down -v` as routine maintenance. Back up persistent data before migrations or replacement. Encrypted daily application backups now run at 03:45 via `ops/vps-backup.sh`, with 30-day retention and the existing age recipient. The existing Vigil backup at 03:15 is preserved. Actual isolated restores were verified during 2026-10-23 maintenance. No off-host destination is configured. Vigil's deployment guide provides a manual PostgreSQL backup procedure.

## Background work, monitoring, and deployment behavior

- FinPulse collector defaults to economic history collection every 21,600 seconds; scheduler checks alerts every 300 seconds. External integrations include BACEN, Coinbase, optional Gemini, configurable SMTP, and optional WhatsApp. Configuration defaults do not establish which optional providers are enabled in production.
- Mailpit is FinPulse's default SMTP sink, not a shared outbound email service. It has no public host port in production.
- Vigil's worker performs scheduled outbound HTTP checks. Preserve its SSRF controls; add integrations through supported configuration rather than weakening checks to reach private networks.
- Shared Prometheus scrapes Vigil API/worker, Node Exporter, and cAdvisor every 15 seconds, plus Relay metrics and Lume API metrics every 30 seconds. The active root config is Lume's generated snapshot layered after Relay; preserve all three Compose files.
- Reuse the existing monitoring deployment when suitable. Add explicit per-project metrics targets and dashboards; do not expose metrics through the public edge.
- cAdvisor is privileged and mounts host/runtime paths; Node Exporter has read-only host filesystem views. Those monitoring permissions are not a template for application containers.
- FinPulse has `core.hooksPath=.githooks` enabled. Its documented post-commit workflow can deploy automatically. Inspect the hook/workflow before committing; `make ship` also pushes. Deployment scripts use a lock, affected-service verification, health checks and image rollback state under `.git`.
- Vigil migrations run via the `tools` profile service `vigil-migrate`, not on API startup. Follow its deployment guide for migration order and schema-aware rollback.
- Runtime version difference: Vigil API uses `vigil:06dc853`, worker uses `vigil:dda9d32`. Do not assume they run the same build; confirm intended compatibility before upgrades.

## Adding a project on this machine

1. Read this reference and applicable project instructions. Select a unique directory, Compose project name, service aliases, domain, and data ownership. Keep production and development distinct.
2. Check current stacks, host listeners, networks, mounts, free disk and RAM using the commands below. Reserve any new host bindings in this document before starting services.
3. Keep databases, queues and caches on project-owned backend networks. Publish no application host port unless needed; bind diagnostic/development ports to `127.0.0.1`. Join `web-proxy` only with the intended public-facing service.
4. Use project-owned named volumes and secret files outside version control. Document required variables, data paths, backup/restore procedure, and migration commands. Do not borrow existing application databases or privileged monitoring mounts.
5. Add a hostname route through Boniluan's existing Nginx edge using a unique upstream alias. Coordinate DNS and certificate expansion, preserve the ACME path and existing hosts, and verify which edge config source is active. Do not launch another service on host 80/443.
6. Define health/readiness checks, restart behavior, bounded logs and resource needs. Allow capacity for database growth, metrics retention and concurrent builds; the snapshot's free resources are not a capacity reservation.
7. Validate Compose with `config --quiet` (avoids printing resolved secrets), validate Nginx when relevant, and deploy only the intended stack/services. Verify existing routes as well as the new route after a shared edge change.
8. Integrate metrics into the existing observability stack where useful. Record the project, production/development ports, domains, aliases, volumes, environment file locations, background jobs, and operational commands here in the same change.

## Read-only verification commands

Run from `/home/luan/projects`. These inspect state; they do not deploy or restart services.

```bash
# Shared machine inventory
docker compose ls
docker ps -a --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
ss -lntup
docker network ls
docker volume ls
docker stats --no-stream
df -h /
free -h

# Inspect actual mounts without dumping environment variables
docker inspect boniluan-home --format '{{json .Mounts}}'
docker network inspect web-proxy --format '{{json .Containers}}'

# Edge syntax and local health
docker exec boniluan-home nginx -t
curl --fail --max-time 10 --header 'Host: boniluan.com' http://127.0.0.1/health
curl --fail --max-time 10 http://127.0.0.1:8080/readyz

# Exact production Compose selectors
docker compose -p boniluan -f boniluan/compose.yaml ps
docker compose -p finpulse -f finpulse/docker-compose.yml ps
docker compose -p sitio -f sitio/compose.yaml ps
docker compose --env-file /home/luan/.config/vigil/vigil.env -f vigil/deploy/vigil/compose.yaml ps
docker compose --env-file /home/luan/.config/vigil/observability.env -f vigil/deploy/observability/compose.yaml -f relay/deploy/monitoring/shared.override.yaml -f lume/deploy/monitoring/shared.override.yaml ps
docker compose -p lume -f lume/compose.prod.yaml ps
```

For proxy troubleshooting, inspect `docker exec boniluan-home nginx -T` locally and compare it with the repository files. The inspection for this document confirmed Nginx syntax and loaded routes; it did not perform an end-to-end public availability audit. Runtime configuration and mounts take precedence over stale README examples. Update this file whenever the infrastructure changes, and retain the distinction between observed state and intended configuration.

## Shared Kubernetes learning environment (structure updated 2026-09-08)

`platform-lab/` owns the planned `portfolio-lab` kind cluster, its lifecycle commands and ignored `.local/kubeconfig`. Application repositories own their own Kubernetes manifests. `relay/` supplies the first optional deployment in namespace `relay-lab`; additional learning applications can use separate namespaces in the same cluster. No Kubernetes tools were installed or cluster created by this restructuring.

Relay Compose keeps project name `relay-dev` and its own default network. Its
personal deployment also attaches only the API and demo receiver to `web-proxy`,
while metrics joins `vigil-monitoring`. Kind uses its own Docker network, normally
`kind`, and remains optional and inactive. Shared API port 16443 belongs to the
platform; ports 18080 (lab forwarding) and 18081 (active Compose/native allocation)
belong to Relay.

Deleting the platform cluster removes all lab workloads and node-local data. Removing Relay's namespace leaves the cluster and other namespaces intact. Both are separate from the existing Compose deployments. See [platform setup](platform-lab/docs/KUBERNETES.md) and [Relay deployment](relay/docs/KUBERNETES.md).

## Relay durable-ingestion development allocation (2026-09-09)

Repository configuration now allocates the following Relay-only resources. These
are development/test resources, not a production deployment or a public route.

- `relay-dev`: `relay-api`, PostgreSQL `relay-db`, and an on-demand `relay-admin`
  service under the `tools` profile. Network: `relay-dev_default` (project-owned,
  no connection to shared networks). Volume: `relay-dev_relay_pgdata`, owned only
  by Relay's `relay_dev` database and role. API binding remains
  `127.0.0.1:18081`; PostgreSQL has **no published host port**.
- Credentials: ignored `relay/.env`, variable `RELAY_DB_PASSWORD`; use a newly
  generated URL-safe password. Client API tokens are provisioned administratively;
  the database stores only their hashes. Never reuse another project's secrets.
- `relay-test`: `relay-test-db` and `relay-tests`, network `relay-test_default`.
  PostgreSQL database/role `relay_test` uses tmpfs, no persistent volume and no
  published ports. The fixed password in `compose.test.yaml` is only for this
  ephemeral test database. `make test-integration` removes these containers and
  their network after execution.
- Development startup is explicit: `make db`, `make migrate`, `make client
  NAME=local`, `make up`. `make down` retains development data. Migrations do not
  run at API startup. No outbound worker, shared edge change or Kubernetes
  resource is started. The existing Kubernetes manifests are historical scaffold
  examples and require a separately planned database/secret setup for this version.

The earlier statement that Relay has no allocated database or volume describes
the scaffold snapshot; this section supersedes it for repository configuration.

### Relay signing-key file allocation (2026-09-09)

Relay Compose now binds its ignored `.local/keyring.json` read-only into API/admin
containers at `/run/relay/keyring.json`. The file is mode 0600 and owned by the
invoking development user; `make` passes that user's UID/GID as `RELAY_RUN_UID` and
`RELAY_RUN_GID`. No shared credential, service, host port, network or volume is added.
`make keyring` explicitly creates the file without overwriting it; `make
register-keyring` registers encrypted canaries after migration 002. Keep its backup
separate from database dumps. This describes configured allocation; tests use
independent temporary keyrings and do not create development credentials.
See `relay/docs/SIGNING_SECRETS.md` for setup, rotation and restore prerequisites.

### Relay lease-only worker allocation (2026-09-09)

Relay adds opt-in Compose service `relay-worker` under profile `worker`, on its
existing `relay-dev_default` network and database. `make worker` runs a one-claim
lease diagnostic and exits; it sends no HTTP, mounts no keyring, publishes no port
and creates no new volume. It is not started by `make up`. Resource limits are
128 MiB / 0.5 CPU with a five-second stop grace period and bounded JSON logs.
Migration 003 adds reservation metadata to Relay deliveries. Tests use only the
existing ephemeral `relay-test` project; no other application's resources change.

### Relay single-attempt sender allocation (2026-09-09)

Relay adds opt-in `relay-delivery-worker` under Compose profile `delivery`.
`make deliver-once` sends at most one signed HTTPS webhook or recovers one expired
started attempt as unknown and exits. `make up` does not start either worker.
The new service uses the existing Relay database/network and read-only private
`.local/keyring.json` bind, with the invoking user's UID/GID. No new host port,
persistent volume, shared network or credential is allocated. Resource limits:
128 MiB / 0.5 CPU; ten-second stop grace period, bounded JSON logs, no restart.
Migration 004 stores attempt outcomes and new event payload bytes. Tests use the
existing ephemeral Relay test project and local TLS fixtures only. No external
receiver, shared application or Kubernetes configuration is changed or contacted.

### Relay continuous worker mode (2026-09-12)

The existing `relay-delivery-worker` service now defaults to continuous processing
under its opt-in `delivery` profile. `make worker-start` starts it, `make worker-stop`
stops it, and `make deliver-once` explicitly overrides the command for one cycle.
`make up` still starts only API/database. Existing 128 MiB / 0.5 CPU limits,
ten-second stop grace period, read-only keyring, isolated network and no-restart
policy are unchanged; no additional service, port, volume or credential is allocated.
Migration 006 adds a durable 60-second destination cooldown for unavailable keys.
This records configured behavior, not an enabled development/production deployment.
Tests use only Relay's ephemeral DB and local TLS fixtures, including a temporary
pause of that test DB to verify continuous-worker outage recovery.

### Relay institutional site (2026-09-13)

`https://relay.boniluan.com` is a public English static project page, served by
the existing `boniluan-home` Nginx edge on its existing ports 80/443. Cloudflare
proxies DNS. Boniluan's `nginx/relay.conf` owns routing; its Compose web service
adds a read-only bind from `/home/luan/projects/relay/site` to
`/usr/share/nginx/relay`. No Relay API, database or worker is started or exposed,
and no new host port, Docker network, container or named volume is allocated.
Only the static directory is mounted. Other application routes are unchanged.

A separate Let's Encrypt lineage `relay.boniluan.com` resides in the existing
`boniluan_letsencrypt` volume; the existing multi-domain certificate is unchanged.
Initial expiry is 2026-12-12. The current Certbot 12-hour renewal loop and Nginx
six-hour reload loop cover it. HTTP ACME challenges use the existing
`boniluan_certbot-webroot` volume. See `relay/docs/SITE.md` for verification,
updates, and rollback. At that initial rollout, API paths returned 404; the active public deployment
below supersedes this state.

### Relay private observability allocation (2026-09-15)

Configured, opt-in; not activated in the shared monitoring deployment by this
change. Relay's `compose.metrics.yaml` adds `relay-metrics`, running the same Go
binary as a dedicated `metrics-server` process. It joins `relay-dev_default` and
external `vigil-monitoring` with alias `relay-metrics`, listening internally on
9091 with no published host port or public-edge connection. Only the exporter
joins monitoring; Relay's API/database/worker networking stays unchanged. The
exporter uses the existing Relay database URL, mounts no signing keyring, creates
no persistent volume, and has 128 MiB / 0.5 CPU limits and bounded logs.

Native interactive exporter default reserves `127.0.0.1:18082`; it was verified
unused before allocation and was not started on the host. The API remains on
its existing 18081 binding.

Relay owns optional `deploy/monitoring/shared.override.yaml`, alert/scrape files,
and a generator for ignored `.local/prometheus.integrated.yml`. The override
replaces only Prometheus's root config mount and adds a read-only rules directory;
it preserves the existing `vigil-prometheus-data` volume and other services.
Generation and validation do not edit Vigil sources or activate this override.
Before deployment, regenerate from current shared config, compare its recorded
source hash, validate rules/config, and recreate only Prometheus with the override.
No Grafana dashboard, Alertmanager or external notification route is allocated.
See `relay/docs/OBSERVABILITY.md` for activation, verification and rollback.

`make demo-recovery` runs temporary exporter/diagnostic-worker/Prometheus
containers on the existing `relay-test_default` network, with tmpfs Prometheus
storage and Relay's existing disposable test DB. It publishes no host ports,
pauses only that test database and removes the demo stack afterward. The verified
demo exercised lease crash/recovery and real Prometheus alert firing/resolution;
no shared service or external receiver was contacted.

### Relay monitoring activated (2026-09-15)

This deployment supersedes the earlier configured-only Relay monitoring state.
Created `relay-dev_relay_pgdata` and started `relay-dev-relay-db-1` on
`relay-dev_default`; initialized a fresh `relay_dev` database through migration
010. Newly generated, project-exclusive credentials reside in ignored
`relay/.env` (0600). No existing Relay volume was present before initialization.
Started `relay-dev-relay-metrics-1` on Relay's backend plus `vigil-monitoring`,
private alias `relay-metrics:9091`. Both containers are healthy, publish no host
ports, and retain `restart: no` for this development deployment. Restart explicitly
with Relay's `make db` and `make metrics-start` after host maintenance/reboot.
No API, delivery worker, signing keyring or external notification route was started.

Recreated only `vigil-observability-prometheus-1`, applying the existing Vigil
Compose file followed by Relay's `deploy/monitoring/shared.override.yaml`, with
the existing observability environment file. The data mount remains
`vigil-prometheus-data`; the old `vigil-observability_prometheus_data` volume was
left untouched. Config mounts now read Relay's ignored generated root config
and read-only `deploy/monitoring` rules directory. Preserve this override in future
Prometheus deployments and regenerate from current Vigil configuration before
upgrades; rollback commands are in Relay's OBSERVABILITY.md.

All five targets (Relay, Vigil API/worker, Node Exporter and cAdvisor) were verified
up; all four Relay rules were evaluated, healthy and inactive. Container IDs for
all other running applications were unchanged. Vigil repository files, Grafana,
edge routing and existing credentials/data were not modified.

### Relay Telegram routing activated (2026-09-15)

Relay now runs `relay-dev-relay-alertmanager-1` (prom/alertmanager:v0.34.0),
only on existing `vigil-monitoring`, alias `relay-alertmanager:9093`. No host
port, new network, named volume, database access or public endpoint is allocated.
Private credential files live in Relay's ignored `.local/telegram` (0700;
files 0600), mounted read-only. Persistent notification/silence state uses
Relay's `.local/alertmanager-data` (0700), owned by the invoking UID/GID.
Restart policy: unless-stopped. Limits: 128 MiB, 0.5 CPU; bounded container logs.

Shared Prometheus was recreated with the existing Relay override and data volume,
adding only the Relay Alertmanager destination. All five targets remain healthy;
other running container IDs were preserved. Future generation must use Relay's
`make monitoring-prepare-telegram` to retain notifications. Only allowlisted Relay
warning/critical alerts reach the configured Telegram channel. Discovery and
readiness passed. A subsequent isolated synthetic test confirmed both firing
and resolved messages in the channel: two Telegram notifications, zero failures,
all five monitoring targets healthy, and no service interruption.
See `relay/docs/NOTIFICATIONS.md` for setup, validation and scoped rollback.

### Relay disposable restore drill (2026-09-15)

`make test-restore` creates only `relay-restore-drill_default` (internal network)
and three temporary containers: source/restored PostgreSQL 17.11 and a verifier.
Databases use tmpfs and a drill-exclusive role/database, with no host ports or
production mounts. The verifier mounts only a compiled test binary, and stores
synthetic dump/key artifacts in private temporary directories. No named volumes
or credentials are allocated for persistent service use. Normal exit/signals
remove this stack; interrupted leftovers require inspection before rerunning.
Shared services and Relay's development database are not touched. See Relay's
`docs/BACKUP_RESTORE.md` for checks, limitations and cleanup.

### Relay public API and personal integration deployed (2026-09-15)

This supersedes earlier Relay configured-only/private API statements. The existing
`relay-dev` project/database/volume was preserved and migrated from 010 to 011.
Core image is pinned to `relay:6475be2`; no Kubernetes resource was changed.
API now binds existing reserved `127.0.0.1:18081` and joins `web-proxy` as
`relay-public-api`. The continuous worker is active only on Relay's backend.
API/worker/DB/exporter use `restart: unless-stopped`. Monitoring and Telegram
remain active; shared Prometheus was not recreated during this rollout.

Added optional `relay-demo` (`relay-demo:20260916`), only on `web-proxy` as
`relay-demo-receiver`, internal port 8080 and no published host port. It verifies
signed synthetic events and persists at most 1,000 validated ID/hash/time
receipts in Relay's ignored `.local/demo/data`. It loads only its own
`.local/demo/secrets` signing secret. Directories are 0700, files 0600. It has no DB or master-key access, runs
under the invoking UID/GID, and is limited to 64 MiB/0.25 CPU with bounded logs.
No new shared network or named volume was allocated.

Boniluan's canonical `nginx/relay.conf` now proxies `/api/v1/` and `/demo/hook`;
the root still serves the institutional site. Existing TLS lineage and 80/443
bindings were preserved. Body/rate/connection/time limits apply only to Relay;
private metrics/readiness/admin paths remain inaccessible. Only the shared web
container was recreated after candidate `nginx -t`; all other applications'
container IDs and the shared Prometheus/Alertmanager IDs were preserved.

Master keys live in `.local/keyring.json`, with separate protected copies under
`/home/luan/.config/relay/master-key-backups`. Owner credentials are in Relay's
`.local/operator/credentials`; demo credentials are independent. Pre-migration and
coordinated post-deployment database dumps live in the ignored deployment record
directory referenced by `.local/deploy-current`. These are same-host backups;
off-host backup automation remains pending. No retention deletion was run.

Use Relay's `make deploy-check`, `make deploy-status`, and `make deploy-up`,
retaining all four Compose files and `.local/deploy.env` image selections. The
project name remains
`relay-dev` for continuity; its data is now live personal data, not disposable.
Public HMAC delivery, idempotency, receiver restart/deduplication, auth/ownership,
body/rate limits, origin TLS and all five monitoring targets were verified.
See `relay/docs/DEPLOYMENT.md` for the active setup and release/rollback procedure.

Relay runtime database access was subsequently restricted: `relay_runtime` serves
API/worker without administrative flags, DDL ownership, event DELETE or migration
UPDATE; `relay_metrics` can only read schema version, deliveries and attempts.
Dedicated generated passwords remain in Relay's ignored `.env`; administrative
CLI containers still use the original database owner. Role provisioning is explicit
via `relay/scripts/provision-runtime-roles.py`; future migrations must review grants.
A real signed delivery and negative permission checks passed under these roles.


## Lume production deployed (2026-09-16)

Lume runs as Compose project `lume` with three healthy containers: MariaDB
`lume-db-1` (`mariadb:11.4.13`), FastAPI `lume-api-1`, and Nginx/React
`lume-gateway-1`. API and gateway images use release tag `c4e0e16c8d37`. Production publishes no host ports. MariaDB and the API share
internal `lume_backend`; the API and gateway share internal `lume_frontend`.
Only the gateway joins `web-proxy` as `lume-gateway`; only the API joins
`vigil-monitoring` as `lume-api-metrics`. The dedicated database volume is
`lume_mariadb_data`. Schema revision `0004` was applied explicitly. Runtime and
migration roles were verified as DML-only and schema-owner respectively.

Resource ceilings are 768 MiB/0.75 CPU for MariaDB, 384 MiB/0.75 CPU for the API,
and 128 MiB/0.25 CPU for the gateway. At activation they used approximately
101 MiB, 86 MiB, and 11 MiB. The host had 4.1 GiB memory available and 61 GiB
disk available after deployment. Logs use bounded `json-file` rotation.

The shared Boniluan edge owns `nginx/lume.conf` and proxies
`lume.boniluan.com` to `lume-gateway:8080`. It disables request logging for this
financial application and returns 404 for private metrics/readiness paths. The
existing `boniluan.com` certificate lineage was expanded while preserving all
previous SANs; it now includes Lume and expires 2026-12-15. Certbot renewal and
the six-hour edge reload loop remain unchanged. Existing public routes were
regression-checked after recreating only `boniluan-home`.

Production secrets and the initial credential live under
`/home/luan/.config/lume`; `.env` selects immutable local image tags and remains
ignored. The bootstrap owner is `bonifacio.luan.10@gmail.com`. The generated
initial password is `/home/luan/.config/lume/initial_password`. The owner can now
change it in Settings after confirming the current password; this revokes every
browser and bearer session. Remove the bootstrap file after changing the password.
The operator reset workflow remains available for account recovery.

The latest pre-`0004` encrypted backup is
`/home/luan/backups/lume/lume-20260916T190459Z.sql.gz.age` with a SHA-256 sidecar.
`age` 1.2.1 is installed for this account in `/home/luan/.local/bin`. An isolated
MariaDB/API restore drill passed against its matching `a26f42dadd1e` application
revision, including checksum validation and schema-aware API readiness; the dump
contained one user, four accounts, twelve transactions, and all drill resources
were removed. The age private identity currently remains on this VPS at
`/home/luan/.config/lume/backup.age-key`; make a protected off-host copy. Daily
scheduling and off-host transfer are not yet configured.

Shared Prometheus now applies Vigil's base Compose, Relay's override, then Lume's
`deploy/monitoring/shared.override.yaml`. Lume's generated ignored config preserves
Vigil, Relay, and Alertmanager settings and adds a 30-second private scrape plus
three rules. All six targets were verified up; all Lume rules loaded healthy.
Future monitoring recreations must retain the three-layer command documented in
`lume/docs/OBSERVABILITY.md`.

Lume development reserves loopback `127.0.0.1:15173` for Vite and
`127.0.0.1:18100` for FastAPI under separate project `lume-dev`; neither is
running. Production operations are documented in `lume/docs/DEPLOYMENT.md` and
backup/restore procedures in `lume/docs/BACKUP_RESTORE.md`.

## Security maintenance — 2026-10-23

The current maintenance record is [SECURITY-MAINTENANCE-2026-10-23.md](SECURITY-MAINTENANCE-2026-10-23.md); procedures are in [ops/README.md](ops/README.md). Historical deployment entries below/above retain their original release tags. Current application selectors use local `security-20261023` tags (Lume API: `security-20261023-clean`) and upstream bases use immutable OCI digests.

PHP 8.3.33 was replaced by 8.5.12 in all three FinPulse PHP containers. The host received 34 package upgrades including Docker 29.9.2 and containerd 2.4.2. Ubuntu's 15 phased non-security updates remain subject to normal distribution rollout.

Effective SSH configuration disables password and keyboard-interactive authentication, keeps public keys enabled and root login disabled, and preserves port 2277. UFW permits TCP 2277/80/443 in both address families; current Docker publications expose only 80/443 publicly, with management endpoints on loopback. Future Docker port publications must be audited separately because Docker forwarding bypasses UFW INPUT rules.

Official third-party images still have scanner findings. The chosen policy preserves stable vendor images, isolates host collectors and records remaining findings in the private maintenance directory. No claim of a vulnerability-free host is made.


## 2026-10-28 — BackupDesk restricted export

The general encrypted application backup is now orchestrated by
`backupdesk-publish.timer` at 03:45 Europe/Berlin with persistent missed-run
handling. Its root-owned executables are in `/usr/local/lib/backupdesk`; its
path-only private deployment configuration is `/etc/backupdesk/config.json`.
The previous general user-cron entry was removed after validation. Vigil's
independent 03:15 cron entry remains unchanged.

The existing six data archives remain in `.vps-backups`. Completed exports in
`/srv/backupdesk/backups` add an encrypted allowlisted essentials archive, a
versioned manifest and a sanitized Compose deployment inventory. Historical
data-only batches are explicitly marked. Private data and export copies each
retain 30 days; the Windows application keeps all downloaded copies. Export
copies add server disk usage. Grafana/Prometheus history is excluded.

`vps-backup-reader` uses the existing SSH port 2277 and is restricted to a
read-only SFTP chroot at `/srv/backupdesk`, with no shell, forwarding, Docker
or sudo access. The SSH administrator allowlist explicitly preserves `luan`.
Enrolled public keys are root-managed under `/etc/ssh/authorized_keys`.
The PC generates its own private key; its public key must be enrolled before
normal downloads can start. The age decryption identity is not exported.

Source and operator instructions are in `boniluan/ops/vps/BACKUPDESK.md`.
The Windows app is developed separately in `vps-backup-desktop`; Windows
execution and first-PC enrollment require acceptance on the personal machine.
Server export alone does not establish an off-host copy.


## 2026-12-15 — Prepared BackupDesk completion and DealWatch coverage

The Windows downloader review fixes and DealWatch recovery integration are ready
in source. Production installation and real-batch verification are pending explicit
approval; the current live shared export does not yet include DealWatch. DealWatch
continues its separate daily local SQLite snapshot at 02:55 Europe/Berlin.

The prepared bundle captures the application and Telegram session SQLite databases
through the online backup API, explicit production secrets/configuration and private
media. Historical batch coverage remains immutable. See
[the focused deployment and validation checklist](../../ops/vps/DEPLOY-BACKUPDESK-DEALWATCH.md).
PC enrollment, first off-host download, Windows acceptance and a separately protected
off-host age identity remain necessary before relying on recovery from VPS loss.
