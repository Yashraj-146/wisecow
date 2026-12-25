# Cow wisdom web server

## Prerequisites

```
sudo apt install fortune-mod cowsay socat -y
```

## How to use?

1. Run `./wisecow.sh`
2. Point the browser to server port (default 4499)

## What to expect?
![wisecow](https://github.com/nyrahul/wisecow/assets/9133227/8d6bfde3-4a5a-480e-8d55-3fef60300d98)

# Problem Statement
Deploy the wisecow application as a k8s app

## Requirement
1. Create Dockerfile for the image and corresponding k8s manifest to deploy in k8s env. The wisecow service should be exposed as k8s service.
2. Github action for creating new image when changes are made to this repo
3. [Challenge goal]: Enable secure TLS communication for the wisecow app.

## Expected Artifacts
1. Github repo containing the app with corresponding dockerfile, k8s manifest, any other artifacts needed.
2. Github repo with corresponding github action.
3. Github repo should be kept private and the access should be enabled for following github IDs: nyrahul

---

# How this repo solves it

```
Push to main -> build and test image -> push to GHCR
             -> temporary cluster -> deploy -> test HTTPS -> delete cluster

On your computer:
browser -> https://wisecow.localhost:8443 -> Traefik (HTTPS) -> Service -> Wisecow pods
```

Everything is free. No domain, cloud account or paid service is needed.

| File | Purpose |
|---|---|
| `wisecow.sh` | The web server, still written in Bash |
| `Dockerfile` | Builds the image; runs as a normal user, not root |
| `k8s/` | Kubernetes files |
| `scripts/` | Deploy, test, renew the certificate, clean up |
| `.github/workflows/ci-cd.yml` | Build, push and deployment check |

## Run it on your computer

You need Docker (running), [k3d](https://k3d.io) 5.9 and `kubectl`. The tests also use Python 3, and the renewal script uses `openssl`.

```bash
scripts/deploy-local.sh   # create the cluster and deploy; run again to update
scripts/smoke-test.sh     # check HTTPS
scripts/cleanup.sh        # delete the cluster
```

Open <https://wisecow.localhost:8443>. The browser shows a warning because the certificate comes from our own root CA, which your computer does not know. This is expected. We do not add the root CA to your computer's trusted list. `smoke-test.sh` checks the certificate properly, using `curl --resolve` and the root CA.

To test only the container:

```bash
docker build -t wisecow:local . && scripts/test-app.sh
```

To use `kubectl` with this cluster:

```bash
KUBECONFIG=.kube/config kubectl -n wisecow get pods,service,ingress,certificate
```

The cluster login is kept in `.kube/config` inside this folder. Your own `~/.kube/config` is not changed. The app and the cluster listen only on `127.0.0.1`, so other devices cannot reach them.

## Changes to the original server

- `socat` accepts connections and starts one Bash process for each, up to 20 at once. The original used `nc` with one shared FIFO (pipe file), so it served one person at a time. The FIFO and `nc` are gone.
- Requests are checked. There are limits on size (2 KB first line, 8 KB headers) and time (5 seconds to send the request).
- Replies have correct HTTP headers, and quotes are HTML-escaped.
- `/health` is used by the Kubernetes startup, readiness and liveness probes.
- Temporary files are in a private folder under `/tmp` and are always removed. In Kubernetes, `/tmp` is an `emptyDir` and everything else is read-only.
- On stop, current requests finish first.
- Tini is not used. `scripts/test-app.sh` checks for leftover processes and slow shutdown, and finds neither.

## CI/CD

On every push to `main`, GitHub Actions:

1. **build**: builds the `linux/amd64` image, tests it, and pushes it to GHCR, tagged with the commit ID.
2. **validate-deployment**: deploys that same image to a temporary k3d cluster, tests HTTPS, then deletes the cluster.

**This is a deployment check, not a permanent deployment.** No app keeps running after the workflow, and your computer is not updated. To update your computer, run `scripts/deploy-local.sh`, which builds an image for your own processor.

## Certificates

There are two different certificates:

| | Root CA | App certificate |
|---|---|---|
| File | `k8s/root-ca.yaml` | `k8s/certificate.yaml` |
| Job | Only signs other certificates | Used by Traefik for HTTPS |
| Signed by | Itself | The root CA |
| Lasts | 10 years | 90 days |
| Replaced | By hand, as a planned job | Automatically, 30 days before it ends |

### Renewing the app certificate

cert-manager does this by itself. Clients notice nothing, because the root CA stays the same. To check the dates, or to renew now:

```bash
KUBECONFIG=.kube/config kubectl -n wisecow describe certificate wisecow-tls
scripts/renew-app-certificate.sh
```

### Rotating the root CA

Every client that trusts the old root must get the new one, so do this by hand and before the root's last year. In the last year cert-manager would replace the root by itself, before clients are ready.

1. In `k8s/root-ca.yaml`, add a second `Certificate`. Copy the first one, and use `wisecow-root-ca-2` for both `name` and `secretName`. Run `scripts/deploy-local.sh`.
2. Give clients the new root certificate (`tls.crt` only, never `tls.key`). Let them trust both roots for now.
3. In `k8s/certificate.yaml`, change the `wisecow-ca` issuer's `secretName` to `wisecow-root-ca-2`. Run `scripts/deploy-local.sh`.
4. Run `scripts/renew-app-certificate.sh`, then `scripts/smoke-test.sh`.
5. When all is well, remove the old root from the clients, the YAML file and the cluster.

## Reviewer access

The repo is private, and the reviewer (`nyrahul`) should have read-only access. GitHub allows this only for repos owned by an organization; a free one is enough. On a personal account, collaborators always get write access.

1. In the organization, set the default member permission to **No permission** and invite `nyrahul` as a member.
2. Repo **Settings > Collaborators and teams**: give `nyrahul` **Read**.
3. Package **Settings**: turn off inherited access and give `nyrahul` **Read**. Under **Manage Actions access**, make sure this repo still has **Write**.

## Cost and licenses (checked 25 December 2026)

- **Docker Desktop:** free for personal use, education, non-commercial open source, and businesses with under 250 employees and under $10 million yearly revenue. Others need a paid plan. ([source](https://docs.docker.com/subscription/desktop-license/))
- **GitHub Actions:** private repos on the Free plan get $12 of use a month, about 2,000 Linux minutes. ([source](https://docs.github.com/en/billing/concepts/product-billing/github-actions))
- **GHCR:** image storage and downloads are currently free. ([source](https://docs.github.com/en/billing/concepts/product-billing/github-packages))
- With no payment method on the account, GitHub blocks extra use instead of charging.

## Known limits

- The app is not on the public internet.
- HTTPS ends at Traefik. Traffic from Traefik to the app is plain HTTP inside the cluster.
- The GHCR image is for Intel/AMD processors only.
