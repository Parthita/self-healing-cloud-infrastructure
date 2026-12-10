from .config import NAMESPACE, TARGET_DEPLOYMENT, DRY_RUN, KUBE_CONTEXT, MAX_REPLICAS

def apps_api():
    from kubernetes import client, config
    try:
        config.load_kube_config(context=KUBE_CONTEXT)
    except Exception:
        config.load_incluster_config()
    return client.AppsV1Api()

def execute(action: str, target: str = TARGET_DEPLOYMENT, replicas: int = 2):
    if target != TARGET_DEPLOYMENT or target != "demo-app" or NAMESPACE != "default":
        raise ValueError("Target or namespace is outside the configured hard allowlist")
    if action not in {"restart", "scale"}:
        raise ValueError(f"Action is not executable: {action}")
    if action == "scale" and not (1 <= replicas <= MAX_REPLICAS):
        raise ValueError(f"Replica count must be between 1 and {MAX_REPLICAS}")
    if DRY_RUN:
        return {"dry_run": True, "action": action, "target": target, "namespace": NAMESPACE}
    api = apps_api()
    if action == "restart":
        from datetime import datetime, timezone
        body = {"spec": {"template": {"metadata": {"annotations": {"selfheal/restartedAt": datetime.now(timezone.utc).isoformat()}}}}}
        api.patch_namespaced_deployment(target, NAMESPACE, body)
    elif action == "scale":
        deployment = api.read_namespaced_deployment(target, NAMESPACE)
        current = deployment.spec.replicas or 0
        if replicas <= current:
            raise ValueError("Scale-down and no-op replica changes are disabled")
        if current >= MAX_REPLICAS or replicas > MAX_REPLICAS:
            raise ValueError(f"Replica count must remain at or below {MAX_REPLICAS}")
        api.patch_namespaced_deployment_scale(target, NAMESPACE, {"spec": {"replicas": replicas}})
    return {"dry_run": False, "action": action, "target": target, "namespace": NAMESPACE, "replicas": replicas if action == "scale" else None}
