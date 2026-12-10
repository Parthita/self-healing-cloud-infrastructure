from kubernetes import client, config
from .config import NAMESPACE, TARGET_DEPLOYMENT, DRY_RUN

def apps_api():
    try:
        config.load_kube_config()
    except Exception:
        config.load_incluster_config()
    return client.AppsV1Api()

def execute(action: str, target: str = TARGET_DEPLOYMENT, replicas: int = 3):
    if target != TARGET_DEPLOYMENT:
        raise ValueError("Target is not configured")
    if DRY_RUN:
        return {"dry_run": True, "action": action, "target": target}
    api = apps_api()
    if action == "restart":
        body = {"spec": {"template": {"metadata": {"annotations": {"selfheal/restartedAt": __import__("datetime").datetime.now().isoformat()}}}}}
        api.patch_namespaced_deployment(target, NAMESPACE, body)
    elif action == "scale":
        api.patch_namespaced_deployment_scale(target, NAMESPACE, {"spec": {"replicas": replicas}})
    elif action == "rollback":
        raise NotImplementedError("Rollback requires a known-good revision policy; implement and test before enabling.")
    else:
        raise ValueError(f"Unsupported action: {action}")
    return {"dry_run": False, "action": action, "target": target}
