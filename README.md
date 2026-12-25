# Wisecow

Wisecow is a small web server, written in Bash, that serves words of wisdom from a cow. This repository packages it as a container and runs it on Kubernetes over HTTPS, with an automated CI/CD pipeline.

## What to expect?

![wisecow](https://github.com/nyrahul/wisecow/assets/9133227/8d6bfde3-4a5a-480e-8d55-3fef60300d98)

The joke changes every time the page is loaded.

## Features

- Serves many requests at once, with request checks, size limits and timeouts
- Runs as a non-root user with a read-only filesystem
- Runs two replicas with startup, readiness and liveness probes
- HTTPS through Traefik, with certificates managed by cert-manager
- Image build, tests and deployment check on every push to `main`

## Architecture

```
Browser -> HTTPS -> Traefik Ingress -> Service -> Wisecow pods
```

HTTPS ends at Traefik. Traffic from Traefik to the pods stays inside the cluster.

## Quick start

Requires Docker, [k3d](https://k3d.io) and `kubectl`.

```bash
scripts/deploy-local.sh   # create a local cluster and deploy
scripts/smoke-test.sh     # verify the app over HTTPS
scripts/cleanup.sh        # delete the cluster
```

The app is served at <https://wisecow.localhost:8443>, on the local machine only. Browsers show a certificate warning because the certificate is signed by a private root CA.

## Project structure

| Path | Purpose |
|---|---|
| `wisecow.sh` | Web server |
| `Dockerfile` | Container image |
| `k8s/` | Kubernetes manifests |
| `scripts/` | Deployment, tests, certificate renewal and cleanup |
| `.github/workflows/ci-cd.yml` | CI/CD pipeline |

## CI/CD

| Job | What it does |
|---|---|
| `build` | Builds and tests the `linux/amd64` image, then pushes it to GitHub Container Registry |
| `validate-deployment` | Deploys that image to a temporary Kubernetes cluster, tests it over HTTPS, then deletes the cluster |

The pipeline validates each deployment. It does not host a permanent environment.

## TLS certificates

| | Root CA | App certificate |
|---|---|---|
| Purpose | Signs the app certificate | Secures HTTPS traffic |
| Valid for | 10 years | 90 days |
| Replacement | Planned manual rotation | Automatic renewal, 30 days before expiry |

**App certificate renewal** leaves the root CA unchanged, so clients are not affected.

**Root CA rotation** is a separate process because clients must trust the new root first. A second root CA is created and shared with clients, the issuer is switched to it, the app certificate is reissued, and the old root is then removed.

## License

Released under the [Apache License 2.0](LICENSE). Based on [nyrahul/wisecow](https://github.com/nyrahul/wisecow).
