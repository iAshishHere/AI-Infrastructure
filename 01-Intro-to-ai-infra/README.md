# Getting Started with AI Infra

A local, CPU-only introduction to running an LLM on Kubernetes. You will create a small `kind` cluster, deploy Ollama as the model server, test inference from inside the cluster, and deploy a tiny chat application that calls it.

No GPU, cloud account, or model training is needed. The model runs on the CPU available to Docker Desktop, so responses will be slower than GPU inference.

## What You Will Build

```mermaid
flowchart LR
  Browser[Browser on laptop] -->|localhost:8081 via port-forward| App[Chat app pod on app worker]
  App -->|http://ollama:11434 via ClusterIP Service| Ollama[Ollama pod on inference worker]
  Ollama --> Model[Qwen 2.5 0.5B model on PVC]
```

The cluster has three nodes to make the roles visible: one control-plane node, one worker for the app, and one worker for inference. These are Docker containers managed by `kind`, not three separate machines. The app and Ollama are separate Kubernetes pods, and their `nodeSelector` settings place them on their respective workers.

## Prerequisites

- macOS, Linux, or Windows 10/11. On Windows, use Docker Desktop with the WSL2 backend and run the Bash commands below from an Ubuntu/WSL2 terminal with Docker Desktop WSL integration enabled.
- A working Docker environment: Docker Desktop on macOS/Windows, or Docker Engine (or Docker Desktop) on Linux. Install `kind`, the Docker CLI, and `kubectl` in the terminal you use. Check with `kind version`, `docker version`, and `kubectl version --client`.
- Make at least 4 CPUs and 8 GiB of memory available to Docker; 6 CPUs and 10 GiB is more comfortable. The image and model downloads need internet access and several GB of free disk space.

This lab uses plain Kubernetes YAML so you can see each resource directly.

Check the tools and Docker connection:

```bash
kind version
docker version
kubectl version --client
```

## 1. Create the kind Cluster

The config defines a control plane and two workers, labelled so the app and model server can be scheduled separately. It also bind-mounts the workspace's `.kind-data/ollama` directory from your computer into the inference worker at `/mnt/ollama`. From this project directory, create that host directory before creating the cluster.

macOS, Linux, or WSL2 Bash:
```bash
mkdir -p ../.kind-data/ollama
```

Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force ..\.kind-data\ollama | Out-Null
```

Then create the cluster:
```bash
kind create cluster --config kind/kind-config.yaml
```

In `kind/kind-config.yaml`, `extraMounts.hostPath` is an absolute path for this workspace on the original developer's computer. Change it to the absolute path of your own `../.kind-data/ollama` directory before creating the cluster. On Windows, use a path that Docker Desktop can access, such as a forward-slash path under `C:/Users/...`; with WSL2, use the absolute path visible to Docker Desktop for your WSL workspace. Kind does not automatically apply new `extraMounts` to an already-created cluster; recreate the cluster after changing the mount configuration.

Wait for all three nodes to become ready:

```bash
kubectl get nodes -L workload
kubectl cluster-info --context kind-ai-infra
```

You should see one control-plane node and workers labelled `app` and `inference` in the `workload` column.

## 2. Deploy the Model Server

This lab uses a static local PersistentVolume (PV), so it does not require Helm or a dynamic storage controller. The path is:

```text
laptop ../.kind-data/ollama (relative to this project directory)
  -> /mnt/ollama inside ai-infra-worker2
  -> PV ollama-models
  -> PVC ollama-models in namespace ai-lab
  -> /root/.ollama inside both Ollama containers
```

Create the namespace, static PV, PVC, and Ollama Deployment, in that order:

```bash
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/ollama-pv.yaml
kubectl apply -f k8s/ollama-pvc.yaml
kubectl apply -f k8s/ollama.yaml
```

The PV uses the `local` volume type and `nodeAffinity` to bind `/mnt/ollama` to `ai-infra-worker2`. The PVC requests that PV without a dynamic StorageClass. The Ollama Deployment uses `nodeSelector: workload=inference`, so the pod and its node-local PV stay on the same worker. If the node name differs, run `kubectl get nodes` and update the PV's `nodeAffinity` before applying it.

The Ollama container image contains the Ollama server software; it is not the Qwen model. The init container starts Ollama temporarily, waits for it to respond, and runs `ollama pull qwen2.5:0.5b`. The model is saved to the shared PVC. Kubernetes starts the main Ollama container only after the init container succeeds.

Watch the init-container download in one terminal:

```bash
kubectl logs -n ai-lab deployment/ollama -c download-model -f
```

In another terminal, wait for the Deployment and confirm the PVC is bound:

```bash
kubectl rollout status deployment/ollama -n ai-lab --timeout=20m
kubectl get pv,pvc,pods,services -n ai-lab
```

Both the model-download init container and the main Ollama container mount the claim at `/root/.ollama`. The downloaded model remains in the workspace `../.kind-data/ollama` directory. Recreating the Kind cluster deletes the Kubernetes PV/PVC objects, but does not delete that host directory; apply the PV and PVC again after recreating the cluster. Check the claim with `kubectl get pvc ollama-models -n ai-lab`.

## 3. Test Inference Inside the Cluster

Start a temporary curl pod. It sends a prompt to the Ollama Kubernetes Service and prints the generated response:

```bash
kubectl run inference-test \
  --namespace ai-lab \
  --rm -i \
  --restart=Never \
  --image=curlimages/curl:8.12.1 \
  --command -- curl -sS http://ollama:11434/api/generate \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen2.5:0.5b","prompt":"Explain Kubernetes in one short sentence.","stream":false}'
```

The response is JSON; the generated text is in its `response` field. This check confirms cluster DNS, the Ollama Service, the model server, and model inference all work before adding the chat application.

## 4. Build and Deploy the Chat Application

Build the tiny Python app as a local container image, then load it into the Kind cluster. Kind nodes cannot automatically see images in Docker's local image store, so the load step matters. The app manifest schedules its pod on the worker labelled `workload=app` and configures it to call `http://ollama:11434`.

```bash
docker build -t ai-infra-chat:0.1.0 .
kind load docker-image ai-infra-chat:0.1.0 --name ai-infra
kubectl apply -f k8s/app.yaml
kubectl rollout status deployment/llm-app -n ai-lab --timeout=5m
```

Forward the app Service to a local port on your laptop. Port `8081` is recommended if an existing service, such as Argo CD, already uses `8080`:

```bash
kubectl port-forward -n ai-lab service/llm-app 8081:8080
```

Open <http://localhost:8081> for the chat page. Keep the port-forward terminal open while using the page.

Test the app API from another terminal:

```bash
curl -sS http://localhost:8081/chat \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"What does a Kubernetes Service do? Answer in one sentence."}'
```

To check which process is using port `8080` on macOS/Linux/WSL2:

```bash
lsof -nP -iTCP:8080 -sTCP:LISTEN
```

On Windows PowerShell:

```powershell
Get-NetTCPConnection -LocalPort 8080 -State Listen
```

If `8080` is free, you may use it instead:

```bash
kubectl port-forward -n ai-lab service/llm-app 8080:8080
```

Then open <http://localhost:8080>.

The full request path is: your browser sends the prompt to the chat app through the local port-forward; the chat app sends a separate HTTP request to `http://ollama:11434`; Kubernetes routes that request through the `ollama` ClusterIP Service to the Ollama pod; Ollama runs the Qwen model and returns the generated text through the chat app to your browser. The browser does not connect directly to Ollama. The app does not need to know which node or pod is running Ollama.

## 5. Inspect the Workloads

These commands help connect the AI pieces to Kubernetes concepts you already know:

```bash
kubectl get pods,services -n ai-lab -o wide
kubectl describe pod -n ai-lab -l app=ollama
kubectl logs -n ai-lab deployment/ollama
kubectl logs -n ai-lab deployment/llm-app
kubectl top nodes
kubectl top pods -n ai-lab
```

`kubectl top` requires Metrics Server. If it is not installed in this cluster, skip those two commands for now. Requests and limits in the manifests show how Kubernetes accounts for CPU and memory; they do not make CPU inference fast. The model server is intentionally constrained to one loaded model and one parallel request to keep laptop memory use predictable.

## Troubleshooting

- **`kubectl` cannot connect:** confirm Docker is running and `kubectl config current-context` is `kind-ai-infra`.
- **Model pod is still initializing:** the init container downloads the model. Check `kubectl describe pod -n ai-lab -l app=ollama` and `kubectl logs -n ai-lab deployment/ollama -c download-model`.
- **PVC stays `Pending`:** verify `k8s/ollama-pv.yaml` was applied, its node name matches `kubectl get nodes`, and Ollama's node affinity matches `nodeAffinity` in the PV.
- **Pod is `Pending` or `OOMKilled`:** increase the memory available to Docker, or lower other workloads. The inference pod has a 4 GiB memory limit.
- **App image pull error:** confirm you ran `kind load docker-image ai-infra-chat:0.1.0 --name ai-infra` after building the image.
- **App returns an inference error:** check both deployments' logs and verify the model server is ready with `kubectl get pods,services -n ai-lab`.
- **Inference is slow:** this is expected on CPU. Keep prompts short and allow time for the first request to load the model into memory.
- **TLS image-pull or model-download error:** if your network uses a proxy or TLS inspection, its trusted CA may need to be installed in the Kind node and Ollama container. Ask your network administrator for the approved CA chain; do not disable certificate verification.
- **Port `8080` is already in use:** on macOS/Linux/WSL2, find the listener with `lsof -nP -iTCP:8080 -sTCP:LISTEN`; in Windows PowerShell, use `Get-NetTCPConnection -LocalPort 8080 -State Listen`. Use `8081:8080` for the chat app if another application owns that port.

## Clean Up

Delete the local cluster when you are done. This removes the Kubernetes PVC and PV objects, but the model files remain in `../.kind-data/ollama` on your computer:

```bash
kind delete cluster --name ai-infra
```

To remove the downloaded models completely (this deletes the model files from the workspace host directory), on macOS/Linux/WSL2:

```bash
rm -rf ../.kind-data/ollama/*
```

On Windows PowerShell:

```powershell
Remove-Item ..\.kind-data\ollama\* -Recurse -Force
```

## What to Learn Next

1. Inspect the claim with `kubectl get pvc -n ai-lab` and the cluster-scoped volume with `kubectl get pv`; learn how model artifacts survive pod replacement.
2. Compare Kubernetes requests/limits with actual model CPU and memory use; add Metrics Server if needed.
3. Add a second model-server replica and explore scheduling, resource contention, and model download costs.
4. Compare Ollama with a serving stack such as KServe or vLLM. Start with the serving concepts before adding GPU nodes.

## Project Files

- `kind/kind-config.yaml`: local cluster and worker labels.
- `k8s/namespace.yaml`: isolated learning namespace.
- `k8s/ollama-pv.yaml`: static local PV bound to the inference node.
- `k8s/ollama-pvc.yaml`: PVC request for Ollama model data.
- `k8s/ollama.yaml`: CPU model server, model download, and Service.
- `k8s/app.yaml`: chat application Deployment and Service.
- `app/server.py`: small web UI and HTTP API using only Python's standard library.
- `Dockerfile`: container image for the app.