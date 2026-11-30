# MiniMe: first API service

This first learning milestone serves `GET /` as plain text `hello-world`.

## How the pieces fit

- `main.py` defines the FastAPI application and its endpoint. `PlainTextResponse`
  makes the response text rather than a JSON string with quotes.
- `pyproject.toml` lists FastAPI and Uvicorn, the HTTP server that runs it.
  `uv.lock` records the resolved dependency versions. `.python-version` selects
  Python 3.13. This is an application, so uv manages its environment without
  building or installing MiniMe as a package.
- `Dockerfile` packages these into an image and starts `uvicorn main:app`:
  load the `app` object from `main.py`. Binding to `0.0.0.0` lets requests reach
  the server from outside the container. The process runs as a non-root user.
- `service.yaml` defines a Deployment with one pod and an internal Service.
  The Service selects pods with the label `app: minime-service` and forwards port 8000
  to their named `http` port. The pod requests CPU and memory, but no GPU.

## Run locally

```bash
uv sync
uv run uvicorn main:app --host 127.0.0.1 --port 8000
```

`uv sync` creates `.venv` and installs the locked dependencies. `uv run` uses
that environment without requiring activation. Use `uv add PACKAGE` to add a
dependency and update both `pyproject.toml` and `uv.lock`. The Docker build uses
`uv sync --locked` so an out-of-date lockfile fails the build.

In another terminal:

```bash
curl -i http://localhost:8000/
```

Expect HTTP 200, `Content-Type: text/plain; charset=utf-8`, and `hello-world`.
The response intentionally has no trailing newline.

## Run the container locally

```bash
docker build -t minime:hello-world .
docker run --rm -p 127.0.0.1:8000:8000 minime:hello-world
```

Use the same curl command. Stop the local Python server first if it is using
port 8000.

## Deploy to Kubernetes

### Docker Hub shortcuts

The `justfile` builds `metalcycling/minime:latest` for `linux/amd64` by default.
Log in to Docker Hub before pushing:

```bash
docker login --username metalcycling
just service-build
just service-push
```

`just service-push` also runs the build first. Override the tag or platform when needed:

```bash
just tag=hello-world service-push
just platform=linux/arm64 service-build
```

Deploy the pushed image and open a local connection:

```bash
just service-deploy
just service-port-forward
```

All service and model Kubernetes recipes share `context=omniva-flyte` and
`namespace=flytesnacks-development`. They do not change your current kubectl
context. Override the cluster with `just context=OTHER_CONTEXT service-deploy`
or `just context=OTHER_CONTEXT model-deploy`. To use another existing namespace
or local port:

```bash
just namespace=YOUR_NAMESPACE tag=hello-world service-deploy
just namespace=YOUR_NAMESPACE service_port=8080 service-port-forward
```

`service-deploy` applies the manifest, sets the image to the selected `image:tag`, restarts
the Deployment so re-pushing the same tag takes effect, and waits up to two minutes
for rollout. The manifest always pulls the image when starting a container.
It does not build or push; run `just service-push` first (using the same tag).
Leave port-forward running, then run `curl localhost:8000` in another terminal
(or `curl localhost:8080` for the override above). Press Ctrl-C to stop forwarding.

### Cluster deployment

Choose a registry repository your cluster can pull from, an existing namespace,
and the intended Kubernetes context. Replace the example values below.

For an x86-64 cluster, build a Linux AMD64 image (including when building on an
Apple Silicon Mac):

```bash
docker buildx build --platform linux/amd64 \
  -t YOUR_REGISTRY/minime:hello-world --push .
```

For ARM64 nodes, use `linux/arm64` instead. Private registries need appropriate
pull credentials configured in the cluster.

Change `image:` in `service.yaml` to the exact image tag you pushed, then:

```bash
kubectl --context YOUR_CONTEXT -n YOUR_NAMESPACE apply -f service.yaml
kubectl --context YOUR_CONTEXT -n YOUR_NAMESPACE rollout status deployment/minime-service
kubectl --context YOUR_CONTEXT -n YOUR_NAMESPACE port-forward service/minime-service 8000:8000
```

With port-forward running, use another terminal:

```bash
curl -i http://localhost:8000/
```

The path is: laptop → port-forward → Service-selected pod → Uvicorn → FastAPI.
The Service stays internal; port-forward gives your laptop temporary access.
The locally built Docker image is not automatically available on remote nodes.

## Model server: Qwen3.8-27B

`model.yaml` defines a separate vLLM Deployment and internal Service.
The existing FastAPI service still returns `hello-world`; it is not connected
to the model yet. No additional Python dependencies or custom image are needed
for the model server.

```bash
just model-deploy
```

Model recipes use the same `context` and `namespace` variables as the service
recipes, defaulting to `omniva-flyte` and `flytesnacks-development`.
Override with `just context=OTHER_CONTEXT namespace=OTHER_NAMESPACE model-deploy`
only after providing the expected PVC on that cluster.

The first startup downloads the checkpoint and loads it onto the GPU. While
deployment waits, inspect progress in another terminal:

```bash
just model-status
just model-logs
```

Once ready, keep this running:

```bash
just model-port-forward
```

Then, in another terminal:

```bash
just model-test
```

Expect a JSON chat-completion response with generated text in
`choices[0].message.content`. The test disables thinking for a short initial
response. Model port-forward uses localhost:8001; the existing API uses 8000.
Use `just model_port=8002 model-port-forward` and the same override for
`model-test` if needed.

### What the manifest configures

- vLLM **0.34.0**, pinned by image digest, and model revision
  `37561816e66b5b9153b1b64c10968c18c1e6f4a0`.
- One GPU requested through `nvidia.com/gpu`. No GPU-model selector or
  reservation-bypassing tolerations; Kubernetes chooses an eligible node.
- BF16 weights, text-only model loading, 8,192 tokens of combined input/output
  context, and one active sequence. Additional requests can queue.
- A 90% GPU-memory budget. Actual fit and startup time need verification on the GPU.
- 4 CPU cores and 96 GiB system RAM requested, with limits of 8 cores and 128 GiB.
  These are initial settings to measure, not the model's GPU-memory allocation.
- The existing `fsx-claim` mounted at `/fsx`, with
  `HF_HOME=/fsx/pedrobm/minime/cache`. Hugging Face creates its `hub` cache beneath
  that directory. The manifest neither creates nor changes the shared PVC.
  It does not recursively change permissions or ownership of existing files.
- An 8 GiB memory-backed `/dev/shm` for process communication. Used space counts
  toward the container's system-memory limit; this is not persistent storage.
- `/health` startup, readiness, and liveness checks. Startup permits up to an hour
  for downloads and initialization before health failures trigger a restart.
- `Recreate` updates release the old GPU before starting the new pod. Updates
  therefore have downtime. Reapplying an unchanged manifest does not restart it.

The upstream vLLM image's default user is retained. Unlike our small API image,
we have not imposed UID 10001 on it; cache permissions and runtime compatibility
must be checked when it starts. A cache permission error should be fixed only
for MiniMe's directory, never by recursively changing the shared `/fsx` tree.

The internal model URL will be `http://minime-model:8000/v1` for clients in the
same namespace. Its API model name is `minime-model`, an alias for the pinned
Qwen checkpoint. It has no application authentication and is exposed only by
a ClusterIP Service and localhost port-forward at this stage.

To troubleshoot a Pending or failing pod:

```bash
kubectl --context omniva-flyte -n flytesnacks-development describe pods -l app=minime-model
```

Validation performed before deployment: the Kubernetes API accepted both
resources with `--dry-run=server`, the image tag/digest exists, and all model
recipes passed dry-run expansion. GPU loading and generation remain untested
until the Deployment is actually run.

## References

- [uv project environments](https://docs.astral.sh/uv/concepts/projects/sync/)
- [uv in Docker](https://docs.astral.sh/uv/guides/integration/docker/)
- [FastAPI containers guide](https://fastapi.tiangolo.com/deployment/docker/)
- [Kubernetes port-forward](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_port-forward/)
- [Qwen3.8-27B model card](https://huggingface.co/Qwen/Qwen3.8-27B)
- [vLLM Qwen3.8 serving recipe](https://recipes.vllm.ai/Qwen/Qwen3.8-27B)
- [vLLM on Kubernetes](https://docs.vllm.ai/en/latest/deployment/k8s/)
