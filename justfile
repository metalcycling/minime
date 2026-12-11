image := "metalcycling/minime"
tag := "latest"
platform := "linux/amd64"
namespace := "flytesnacks-development"
service_port := "8000"
context := "omniva-flyte"
model_port := "8001"

# List available commands.
default:
    @just --list

# Build and load the image locally (AMD64 for the cluster).
service-build:
    docker buildx build --platform {{platform}} --load --tag {{image}}:{{tag}} .

# Build the image, then push it to Docker Hub.
service-push: service-build
    docker push {{image}}:{{tag}}

# Deploy to the configured cluster and wait until ready. Push the image first.
service-deploy:
    kubecolor --context {{context}} --namespace {{namespace}} apply --filename service.yaml
    kubecolor --context {{context}} --namespace {{namespace}} set image deployment/minime-service api={{image}}:{{tag}}
    kubecolor --context {{context}} --namespace {{namespace}} rollout restart deployment/minime-service
    kubecolor --context {{context}} --namespace {{namespace}} rollout status deployment/minime-service --timeout=120s

# Show service pod scheduling and readiness status.
service-status:
    kubecolor --context {{context}} --namespace {{namespace}} get pods --selector app=minime-service --output wide

# Keep this running while accessing http://localhost:8000 (or the overridden port).
service-port-forward:
    kubecolor --context {{context}} --namespace {{namespace}} port-forward service/minime-service {{service_port}}:8000

# Deploy the model server to Omniva; first startup may take up to an hour.
model-deploy:
    kubecolor --context {{context}} --namespace {{namespace}} apply --filename model.yaml
    kubecolor --context {{context}} --namespace {{namespace}} rollout status deployment/minime-model --timeout=60m

# Deploy PostgreSQL and wait until ready.
database-deploy:
    kubecolor --context {{context}} --namespace {{namespace}} apply --filename database.yaml
    kubecolor --context {{context}} --namespace {{namespace}} rollout status deployment/minime-database --timeout=10m

# Create the database tables in one transaction.
database-init:
    kubecolor --context {{context}} --namespace {{namespace}} exec --stdin deployment/minime-database --container postgres -- sh -c 'exec psql -X --set=ON_ERROR_STOP=1 --single-transaction --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --file=-' < schema.sql

# Follow model loading and request logs.
model-logs:
    kubecolor --context {{context}} --namespace {{namespace}} logs --follow deployment/minime-model --container vllm

# Show scheduling and readiness status.
model-status:
    kubecolor --context {{context}} --namespace {{namespace}} get pods --selector app=minime-model --output wide

# Expose the model server at localhost:8001, independently of the MiniMe API.
model-port-forward:
    kubecolor --context {{context}} --namespace {{namespace}} port-forward service/minime-model {{model_port}}:8000

# Generate a short response through the running model port-forward.
model-test:
    curl --fail-with-body --max-time 180 http://localhost:{{model_port}}/v1/chat/completions --header 'Content-Type: application/json' --data '{"model":"minime-model","messages":[{"role":"user","content":"Say hello in one short sentence."}],"max_tokens":128,"temperature":0.7,"top_p":0.8,"top_k":20,"presence_penalty":1.5,"chat_template_kwargs":{"enable_thinking":false}}'
